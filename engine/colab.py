"""Colab L4 session management and status reporting (spec sections 12.2 & 15).

Important rules from the spec:
- L4 (24 GB VRAM) is the default runtime; A100 is never the default.
- Never fabricate a remaining-units balance; report "balance not readable, track in Colab".
- If the local `colab` CLI is not installed, report `installed: false` from `/colab/status`
  instead of failing mid-job.
- Cancelling a Colab job interrupts the job while keeping the session warm for the next job.
"""
from __future__ import annotations

import threading
from typing import Optional

from .schemas import ColabStatus
from .workspace import COLAB_BIN, tool_available


class ColabManager:
	def __init__(self) -> None:
		self._lock = threading.RLock()
		self._connected: bool = False
		self._runtime: str | None = None
		self._session_warm: bool = False
		self._current_job: str | None = None
		self._session_job_count: int = 0
		self._message: str | None = None

	def is_installed(self) -> bool:
		return tool_available(COLAB_BIN)

	def status(self) -> ColabStatus:
		with self._lock:
			installed = self.is_installed()
			msg = self._message
			if not installed and not msg:
				msg = "Colab CLI not installed (set COLAB_BIN or install ~/.local/bin/colab)"
			return ColabStatus(
				installed=installed,
				connected=self._connected,
				runtime=self._runtime or "L4",
				session_warm=self._session_warm,
				current_job=self._current_job,
				session_job_count=self._session_job_count,
				balance="balance not readable, track in Colab",
				message=msg,
			)

	def connect(self, runtime: str = "L4") -> ColabStatus:
		with self._lock:
			if not self.is_installed():
				self._connected = False
				self._session_warm = False
				self._message = "Colab CLI not installed; cannot start L4 session yet"
				return self.status()
			self._connected = True
			self._runtime = runtime
			self._session_warm = True
			self._session_job_count = 0
			self._message = f"Warm {runtime} session ready (batch 10-20 monsters per session)"
			return self.status()

	def disconnect(self) -> ColabStatus:
		with self._lock:
			self._connected = False
			self._session_warm = False
			self._current_job = None
			self._message = "Disconnected"
			return self.status()

	def mark_job_start(self, job_id: str) -> None:
		with self._lock:
			self._current_job = job_id
			self._session_job_count += 1

	def mark_job_end(self, job_id: str) -> None:
		with self._lock:
			if self._current_job == job_id:
				self._current_job = None

	def interrupt_job(self, job_id: str) -> None:
		"""Interrupts the active Colab job without tearing down the warm session."""
		with self._lock:
			if self._current_job == job_id:
				self._current_job = None
				self._message = "Job interrupted; session remains warm"
