"""Embedded Antigravity (agy CLI) bridge for Roblox Forge Desktop App.

Runs the user's authenticated ~/.local/bin/agy (Pro subscription, zero API key)
in streaming NDJSON mode (--output-format stream-json) with multi-turn
conversation persistence (--conversation <id>) and full MCP access to both
Roblox Forge (every UI button & pipeline stage) and Roblox Studio!
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from .workspace import AGY_BIN, REPO_ROOT

DEFAULT_MODEL = "gemini-4-neon-high"


class AgyBridge:
	def __init__(self, emit: Callable[[dict[str, Any]], Awaitable[None]]):
		self._emit = emit
		self.conversation_id: str | None = None
		self.model: str = DEFAULT_MODEL
		self.busy: bool = False
		self.messages: list[dict[str, Any]] = []
		self._proc: asyncio.subprocess.Process | None = None
		self._cached_models: list[dict[str, str]] | None = None

	def state_snapshot(self) -> dict[str, Any]:
		return {
			"available": Path(AGY_BIN).exists(),
			"conversationId": self.conversation_id,
			"model": self.model,
			"busy": self.busy,
			"messages": self.messages[-50:],
		}

	def list_models(self) -> list[dict[str, str]]:
		if self._cached_models is not None:
			return self._cached_models
		if not Path(AGY_BIN).exists():
			return []
		try:
			proc = subprocess.run(
				[AGY_BIN, "models"],
				stdout=subprocess.PIPE,
				stderr=subprocess.STDOUT,
				text=True,
				timeout=15,
			)
			models: list[dict[str, str]] = []
			for line in proc.stdout.splitlines():
				if "\t" in line:
					mid, label = line.split("\t", 1)
					models.append({"id": mid.strip(), "label": label.strip()})
			if models:
				self._cached_models = models
			return models
		except Exception:
			return [
				{"id": "gemini-4-neon-high", "label": "Gemini 4 Neon (High)"},
				{"id": "gemini-4-neon-medium", "label": "Gemini 4 Neon (Medium)"},
				{"id": "gemini-4-carbon-medium", "label": "Gemini 4 Carbon (Medium)"},
				{"id": "claude-sonnet-5-5-high", "label": "Claude Sonnet 5.5 (High)"},
			]

	async def reset(self) -> dict[str, Any]:
		await self.stop()
		self.conversation_id = None
		self.messages = []
		await self._emit({"type": "agy_state", "agy": self.state_snapshot()})
		return self.state_snapshot()

	async def stop(self) -> None:
		if self._proc and self._proc.returncode is None:
			try:
				self._proc.terminate()
			except Exception:
				pass
		self.busy = False

	async def send_prompt(
		self,
		user_text: str,
		workspace: str,
		studio_context: dict[str, Any],
		model: str | None = None,
	) -> None:
		if not Path(AGY_BIN).exists():
			raise RuntimeError(f"agy CLI not found at {AGY_BIN}")
		if self.busy:
			raise RuntimeError("AGY is already processing a turn. Click Stop first.")

		if model:
			self.model = model

		self.busy = True
		user_msg = {
			"id": f"u_{int(time.time() * 1000)}",
			"role": "user",
			"text": user_text,
			"ts": time.time(),
		}
		assistant_msg: dict[str, Any] = {
			"id": f"a_{int(time.time() * 1000)}",
			"role": "assistant",
			"text": "",
			"tools": [],
			"status": "streaming",
			"ts": time.time(),
		}
		self.messages.append(user_msg)
		self.messages.append(assistant_msg)
		await self._emit({"type": "agy_state", "agy": self.state_snapshot()})

		# Inject live app state so AGY knows exactly what is on screen and how to drive every button
		ctx_block = (
			"[Roblox Forge Desktop Live Context]\n"
			f"Workspace: {workspace}\n"
			f"Selected Asset: {studio_context.get('selectedAsset') or 'none'}\n"
			f"Loaded Model: {studio_context.get('selectedModel') or 'none'}\n"
			f"Active Tab: {studio_context.get('activeTab')}\n"
			f"Shading: {studio_context.get('shadingMode')} | Camera: {studio_context.get('cameraPreset')}\n"
			f"Mesh Stats: {json.dumps(studio_context.get('meshStats'))}\n"
			f"Selected Joint: {studio_context.get('selectedJoint') or 'none'}\n"
			f"Staged in assets/import/: {studio_context.get('importFiles')}\n"
			"You are embedded inside the Roblox Forge Desktop App. You have live programmatic control over EVERY "
			"button, viewport camera, shading mode, joint editor, animation player, and pipeline job via the "
			"`roblox-forge_forge` MCP tools (`forge_ui_action`, `forge_capture_viewport`, `queue_pipeline_job`, "
			"`batch_pipeline_stage`, `stage_for_studio_import`, `save_joints`, etc.), as well as `Roblox_Studio` MCP "
			"for direct Roblox Studio import and Luau execution.\n\n"
			f"User request:\n{user_text}"
		)

		cmd = [
			AGY_BIN,
			"-p", ctx_block,
			"--output-format", "stream-json",
			"--mode", "auto",
			"--model", self.model,
			"--add-dir", str(REPO_ROOT),
		]
		if self.conversation_id:
			cmd += ["--conversation", self.conversation_id]

		env = os.environ.copy()
		extra_paths = [
			os.path.expanduser("~/.local/bin"),
			"/opt/homebrew/bin",
			"/usr/local/bin",
		]
		env["PATH"] = ":".join(extra_paths + [env.get("PATH", "")])

		try:
			proc = await asyncio.create_subprocess_exec(
				*cmd,
				cwd=workspace,
				env=env,
				stdout=asyncio.subprocess.PIPE,
				stderr=asyncio.subprocess.STDOUT,
			)
			self._proc = proc
			assert proc.stdout is not None

			async for raw_line in proc.stdout:
				line = raw_line.decode("utf-8", errors="replace").strip()
				if not line:
					continue
				if not line.startswith("{"):
					continue
				try:
					ev = json.loads(line)
				except Exception:
					continue

				ev_type = ev.get("event")
				if ev_type == "init":
					cid = ev.get("conversation_id")
					if cid:
						self.conversation_id = cid
				elif ev_type == "step_update":
					su = ev.get("step_update", {})
					st = su.get("step_type", "")
					delta = su.get("text_delta", "")
					if st == "agent_response" and delta:
						assistant_msg["text"] += delta
						await self._emit({
							"type": "agy_delta",
							"messageId": assistant_msg["id"],
							"delta": delta,
						})
					elif st and st not in ("user_input", "agent_response"):
						# Record tool / step activity cleanly
						tool_label = su.get("tool_name") or su.get("title") or st
						state = su.get("state", "ACTIVE")
						existing = next((t for t in assistant_msg["tools"] if t["stepIndex"] == su.get("step_index")), None)
						if existing:
							existing["state"] = state
							if tool_label:
								existing["name"] = tool_label
						else:
							assistant_msg["tools"].append({
								"stepIndex": su.get("step_index"),
								"name": tool_label,
								"state": state,
							})
						await self._emit({
							"type": "agy_tool",
							"messageId": assistant_msg["id"],
							"tools": assistant_msg["tools"],
						})
				elif ev_type == "result":
					res = ev.get("result", {})
					if res.get("conversation_id"):
						self.conversation_id = res["conversation_id"]
					if res.get("status") == "ERROR" and res.get("error"):
						assistant_msg["error"] = res["error"]
						if not assistant_msg["text"]:
							assistant_msg["text"] = f"Error: {res['error']}"
					elif res.get("response") and not assistant_msg["text"]:
						assistant_msg["text"] = res["response"]
					assistant_msg["usage"] = res.get("usage")
					assistant_msg["durationSec"] = res.get("duration_seconds")

			await proc.wait()
			assistant_msg["status"] = "error" if assistant_msg.get("error") else "done"
		except Exception as exc:
			assistant_msg["status"] = "error"
			assistant_msg["error"] = str(exc)
			assistant_msg["text"] = assistant_msg["text"] or f"Error running agy: {exc}"
		finally:
			self.busy = False
			self._proc = None
			await self._emit({"type": "agy_state", "agy": self.state_snapshot()})
