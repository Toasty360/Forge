"""DAG executor, job queue, cancellation, and WebSocket event hub (spec section 9)."""
from __future__ import annotations

import asyncio
import json
import subprocess
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from .colab import ColabManager
from .nodes import NodeSpec, get_handler, get_spec, resolve_executor, resource_class, validate_run_item
from .schemas import (
	AssetRecord,
	BatchEdge,
	ExecutorName,
	JobDetail,
	JobRecord,
	RunBatchRequest,
	RunItem,
)
from .store import Store, StoreError, new_id, now_iso


class CycleError(Exception):
	def __init__(self, cycle: list[str]):
		super().__init__(f"Graph contains a cycle: {' -> '.join(cycle)}")
		self.cycle = cycle


class ValidationError(Exception):
	def __init__(self, errors: dict[str, list[str]]):
		msg = "; ".join(f"{nid}: {', '.join(errs)}" for nid, errs in errors.items())
		super().__init__(msg)
		self.errors = errors


def find_cycle(node_ids: list[str], edges: list[BatchEdge]) -> list[str] | None:
	"""Returns a list of node IDs forming a cycle, or None if acyclic."""
	node_set = set(node_ids)
	adj: dict[str, list[str]] = defaultdict(list)
	for e in edges:
		if e.source in node_set and e.target in node_set:
			if e.source == e.target:
				return [e.source, e.target]
			adj[e.source].append(e.target)

	state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
	parent: dict[str, str] = {}

	for start in node_ids:
		if state.get(start, 0) != 0:
			continue
		stack: list[tuple[str, int]] = [(start, 0)]
		state[start] = 1
		while stack:
			u, idx = stack[-1]
			neighbors = adj.get(u, [])
			if idx < len(neighbors):
				stack[-1] = (u, idx + 1)
				v = neighbors[idx]
				st = state.get(v, 0)
				if st == 1:
					# Reconstruct cycle
					cyc = [v, u]
					cur = u
					while cur != v and cur in parent:
						cur = parent[cur]
						cyc.append(cur)
					cyc.reverse()
					return cyc
				if st == 0:
					parent[v] = u
					state[v] = 1
					stack.append((v, 0))
			else:
				state[u] = 2
				stack.pop()
	return None


def topo_sort(node_ids: list[str], edges: list[BatchEdge]) -> list[str]:
	"""Kahn's algorithm preserving input order as tie-breaker. Raises CycleError on cycle."""
	cyc = find_cycle(node_ids, edges)
	if cyc:
		raise CycleError(cyc)

	node_set = set(node_ids)
	order_idx = {nid: i for i, nid in enumerate(node_ids)}
	adj: dict[str, list[str]] = defaultdict(list)
	indeg: dict[str, int] = {nid: 0 for nid in node_ids}
	for e in edges:
		if e.source in node_set and e.target in node_set:
			adj[e.source].append(e.target)
			indeg[e.target] += 1

	ready = sorted([nid for nid, d in indeg.items() if d == 0], key=lambda n: order_idx[n])
	q = deque(ready)
	out: list[str] = []
	while q:
		u = q.popleft()
		out.append(u)
		newly: list[str] = []
		for v in adj.get(u, []):
			indeg[v] -= 1
			if indeg[v] == 0:
				newly.append(v)
		for v in sorted(newly, key=lambda n: order_idx[n]):
			q.append(v)

	if len(out) != len(node_ids):
		raise CycleError([n for n in node_ids if n not in set(out)])
	return out


class EventHub:
	def __init__(self) -> None:
		self._clients: set[WebSocket] = set()
		self._lock = asyncio.Lock()

	async def connect(self, ws: WebSocket) -> None:
		await ws.accept()
		async with self._lock:
			self._clients.add(ws)

	async def disconnect(self, ws: WebSocket) -> None:
		async with self._lock:
			self._clients.discard(ws)

	async def broadcast(self, event: dict[str, Any]) -> None:
		payload = json.dumps(event)
		async with self._lock:
			clients = list(self._clients)
		dead: list[WebSocket] = []
		for ws in clients:
			try:
				await ws.send_text(payload)
			except Exception:
				dead.append(ws)
		if dead:
			async with self._lock:
				for ws in dead:
					self._clients.discard(ws)


class JobContext:
	def __init__(
		self,
		executor_mgr: "Executor",
		job: JobRecord,
		spec: NodeSpec,
		item: RunItem,
		asset_id: str,
		asset_dir: Path,
		log_file: Path,
		cancel_event: asyncio.Event,
	) -> None:
		self._mgr = executor_mgr
		self.store = executor_mgr.store
		self.colab = executor_mgr.colab
		self.job = job
		self.job_id = job.job_id
		self.project_id = job.project_id
		self.node_id = job.node_id
		self.spec = spec
		self.item = item
		self.properties = {**spec.defaults(), **item.properties}
		self.inputs = dict(item.inputs)
		self.text_inputs = dict(item.text_inputs)
		self.executor: ExecutorName = job.executor
		self.asset_id = asset_id
		self.asset_dir = asset_dir
		self.log_file = log_file
		self.cancel_event = cancel_event
		self.subprocess: subprocess.Popen[Any] | None = None

	def first_input_asset(self, port: str) -> AssetRecord | None:
		val = self.inputs.get(port)
		aid = val[0] if isinstance(val, list) and val else (val if isinstance(val, str) else None)
		if not aid:
			return None
		try:
			return self.store.get_asset(aid)
		except StoreError:
			return None

	def log(self, line: str) -> None:
		ts = now_iso()
		formatted = f"[{ts}] {line}"
		with self.log_file.open("a", encoding="utf-8") as f:
			f.write(formatted + "\n")
		self._mgr.emit_soon({
			"type": "log",
			"job_id": self.job_id,
			"project_id": self.project_id,
			"node_id": self.node_id,
			"line": formatted,
		})

	async def emit_progress(self, percent: float | None = None, stage: str | None = None) -> None:
		self.job.progress = percent
		self.job.stage = stage
		await self._mgr.hub.broadcast({
			"type": "progress",
			"job_id": self.job_id,
			"project_id": self.project_id,
			"node_id": self.node_id,
			"percent": percent,
			"stage": stage,
		})

	async def check_cancelled(self) -> None:
		if self.cancel_event.is_set():
			raise asyncio.CancelledError()


class Executor:
	def __init__(self, store: Store, colab: ColabManager, hub: EventHub) -> None:
		self.store = store
		self.colab = colab
		self.hub = hub
		self._jobs: dict[str, JobRecord] = {}
		self._job_order: list[str] = []
		self._tasks: dict[str, asyncio.Task[Any]] = {}
		self._cancel_events: dict[str, asyncio.Event] = {}
		self._contexts: dict[str, JobContext] = {}
		self._semaphores: dict[str, asyncio.Semaphore] = {
			"colab": asyncio.Semaphore(1),
			"gpu": asyncio.Semaphore(1),
			"light": asyncio.Semaphore(2),
		}

	def emit_soon(self, event: dict[str, Any]) -> None:
		try:
			loop = asyncio.get_running_loop()
			loop.create_task(self.hub.broadcast(event))
		except RuntimeError:
			pass

	def list_jobs(self, project_id: str | None = None, limit: int = 100) -> list[JobRecord]:
		ids = self._job_order[-limit:]
		out = [self._jobs[jid] for jid in ids if jid in self._jobs]
		if project_id:
			out = [j for j in out if j.project_id == project_id]
		return out

	def get_job_detail(self, job_id: str, tail_lines: int = 200) -> JobDetail:
		job = self._jobs.get(job_id)
		if not job:
			raise StoreError(f"job not found: {job_id}", 404)
		log_tail: list[str] = []
		p = Path(job.log_path)
		if p.is_file():
			lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
			log_tail = lines[-tail_lines:]
		return JobDetail(**job.model_dump(), log_tail=log_tail)

	def _create_job(self, item: RunItem, spec: NodeSpec, batch_id: str | None = None) -> JobRecord:
		job_id = new_id("j")
		executor = resolve_executor(spec, item.properties)
		log_path = self.store.log_path(item.project_id, job_id)
		log_path.write_text("", encoding="utf-8")
		job = JobRecord(
			job_id=job_id,
			project_id=item.project_id,
			node_id=item.node_id,
			node_type=item.node_type,
			title=item.title or spec.title,
			executor=executor,
			state="queued",
			batch_id=batch_id,
			created_at=now_iso(),
			log_path=str(log_path),
		)
		self._jobs[job_id] = job
		self._job_order.append(job_id)
		self._cancel_events[job_id] = asyncio.Event()
		return job

	async def run_node(self, item: RunItem) -> str:
		self.store.folder(item.project_id)  # validate project exists
		try:
			spec = get_spec(item.node_type)
		except KeyError as e:
			raise StoreError(str(e), 422) from e

		problems = validate_run_item(spec, item)
		if problems:
			raise ValidationError({item.node_id: problems})

		job = self._create_job(item, spec)
		await self.hub.broadcast({"type": "queued", "job": job.model_dump(mode="json")})
		task = asyncio.create_task(self._execute_one(job, spec, item))
		self._tasks[job.job_id] = task
		return job.job_id

	async def run_batch(self, req: RunBatchRequest) -> tuple[str, list[str], list[str]]:
		self.store.folder(req.project_id)
		if not req.items:
			return new_id("b"), [], []

		by_id: dict[str, RunItem] = {it.node_id: it for it in req.items}
		node_ids = [it.node_id for it in req.items]
		ordered_ids = topo_sort(node_ids, req.edges)

		# Skip done, non-stale nodes (spec section 9)
		skipped: list[str] = []
		to_run: list[str] = []
		for nid in ordered_ids:
			it = by_id[nid]
			spec = get_spec(it.node_type)
			if not spec.runnable:
				skipped.append(nid)
				continue
			if it.state == "done":
				skipped.append(nid)
				continue
			to_run.append(nid)

		# Validate inputs, allowing ports fed by earlier nodes in `to_run`
		to_run_set = set(to_run)
		errors: dict[str, list[str]] = {}
		for nid in to_run:
			it = by_id[nid]
			spec = get_spec(it.node_type)
			pending_ports = {e.target_port for e in req.edges if e.target == nid and e.source in to_run_set}
			probs = validate_run_item(spec, it, pending_ports=pending_ports)
			if probs:
				errors[nid] = probs
		if errors:
			raise ValidationError(errors)

		batch_id = new_id("b")
		jobs: list[tuple[JobRecord, NodeSpec, RunItem]] = []
		for nid in to_run:
			it = by_id[nid]
			spec = get_spec(it.node_type)
			job = self._create_job(it, spec, batch_id=batch_id)
			jobs.append((job, spec, it))
			await self.hub.broadcast({"type": "queued", "job": job.model_dump(mode="json")})

		# Run the batch sequentially in topological order so freshly produced outputs feed downstream nodes
		async def _run_chain() -> None:
			produced: dict[str, str] = {}  # node_id -> new asset_id
			failed: set[str] = set()
			upstream_of: dict[str, set[str]] = defaultdict(set)
			for e in req.edges:
				if e.source in to_run_set and e.target in to_run_set:
					upstream_of[e.target].add(e.source)

			for job, spec, item in jobs:
				if self._cancel_events[job.job_id].is_set():
					await self._mark_cancelled(job)
					failed.add(item.node_id)
					continue
				if any(u in failed for u in upstream_of.get(item.node_id, set())):
					await self._mark_cancelled(job, reason="Upstream node in batch failed or was cancelled")
					failed.add(item.node_id)
					continue

				# Substitute freshly produced outputs from upstream nodes in this batch
				patched_inputs = dict(item.inputs)
				for port, sources in item.input_sources.items():
					cur = patched_inputs.get(port)
					if isinstance(cur, list):
						new_list = list(cur)
						for i, src_nid in enumerate(sources):
							if src_nid and src_nid in produced and i < len(new_list):
								new_list[i] = produced[src_nid]
						patched_inputs[port] = new_list
					elif sources and sources[0] and sources[0] in produced:
						patched_inputs[port] = produced[sources[0]]
				# Also substitute via batch edges directly if input_sources wasn't supplied
				for e in req.edges:
					if e.target == item.node_id and e.source in produced:
						port_spec = spec.input_port(e.target_port)
						if port_spec and port_spec.multi:
							existing = patched_inputs.get(e.target_port)
							lst = list(existing) if isinstance(existing, list) else ([existing] if existing else [])
							if produced[e.source] not in lst:
								lst.append(produced[e.source])
							patched_inputs[e.target_port] = lst
						else:
							patched_inputs[e.target_port] = produced[e.source]

				patched_item = item.model_copy(update={"inputs": patched_inputs})
				asset_id = await self._execute_one(job, spec, patched_item)
				if asset_id:
					produced[item.node_id] = asset_id
				else:
					failed.add(item.node_id)

		chain_task = asyncio.create_task(_run_chain())
		for job, _, _ in jobs:
			self._tasks[job.job_id] = chain_task
		return batch_id, [j.job_id for j, _, _ in jobs], skipped

	async def _mark_cancelled(self, job: JobRecord, reason: str = "Cancelled") -> None:
		job.state = "cancelled"
		job.finished_at = now_iso()
		job.error = reason
		with Path(job.log_path).open("a", encoding="utf-8") as f:
			f.write(f"[{now_iso()}] {reason}\n")
		await self.hub.broadcast({
			"type": "cancelled",
			"job_id": job.job_id,
			"project_id": job.project_id,
			"node_id": job.node_id,
			"reason": reason,
		})

	async def _execute_one(self, job: JobRecord, spec: NodeSpec, item: RunItem) -> str | None:
		bucket = resource_class(spec, job.executor)
		sem = self._semaphores[bucket]
		cancel_ev = self._cancel_events[job.job_id]

		async with sem:
			if cancel_ev.is_set():
				await self._mark_cancelled(job)
				return None

			asset_id, asset_dir = self.store.reserve_asset(job.project_id)
			ctx = JobContext(self, job, spec, item, asset_id, asset_dir, Path(job.log_path), cancel_ev)
			self._contexts[job.job_id] = ctx

			job.state = "running"
			job.started_at = now_iso()
			job.progress = 0.0
			job.stage = "Starting"
			if job.executor == "colab":
				self.colab.mark_job_start(job.job_id)

			await self.hub.broadcast({
				"type": "progress",
				"job_id": job.job_id,
				"project_id": job.project_id,
				"node_id": job.node_id,
				"percent": 0,
				"stage": "Starting",
				"executor": job.executor,
			})

			try:
				handler = get_handler(spec.type)
				if handler is None:
					raise RuntimeError(f"No handler registered for {spec.type}")
				draft = await handler(ctx)
				await ctx.check_cancelled()
				rec = self.store.commit_asset(job.project_id, asset_id, draft, job.node_id)
				job.state = "done"
				job.finished_at = now_iso()
				job.progress = 100.0
				job.stage = "Done"
				job.asset_id = rec.asset_id
				ctx.log(f"Done -> asset {rec.asset_id} ({rec.path})")
				await self.hub.broadcast({
					"type": "done",
					"job_id": job.job_id,
					"project_id": job.project_id,
					"node_id": job.node_id,
					"executor": job.executor,
					"asset_id": rec.asset_id,
					"asset": rec.model_dump(mode="json"),
					"started_at": job.started_at,
					"finished_at": job.finished_at,
				})
				return rec.asset_id
			except asyncio.CancelledError:
				self.store.discard_reserved(job.project_id, asset_id)
				if job.executor == "colab":
					self.colab.interrupt_job(job.job_id)
				await self._mark_cancelled(job)
				return None
			except Exception as e:
				self.store.discard_reserved(job.project_id, asset_id)
				job.state = "error"
				job.finished_at = now_iso()
				job.error = str(e)
				ctx.log(f"ERROR: {e}")
				tail = self.get_job_detail(job.job_id, tail_lines=40).log_tail
				await self.hub.broadcast({
					"type": "error",
					"job_id": job.job_id,
					"project_id": job.project_id,
					"node_id": job.node_id,
					"message": str(e),
					"log_tail": tail,
				})
				return None
			finally:
				if job.executor == "colab":
					self.colab.mark_job_end(job.job_id)
				self._contexts.pop(job.job_id, None)

	async def cancel_job(self, job_id: str) -> str:
		job = self._jobs.get(job_id)
		if not job:
			raise StoreError(f"job not found: {job_id}", 404)
		if job.state in ("done", "error", "cancelled"):
			return job.state
		ev = self._cancel_events.get(job_id)
		if ev:
			ev.set()
		ctx = self._contexts.get(job_id)
		if ctx and ctx.subprocess and ctx.subprocess.poll() is None:
			try:
				ctx.subprocess.terminate()
			except OSError:
				pass
		if job.executor == "colab":
			self.colab.interrupt_job(job_id)
		return "cancelling"
