"""Moves many files in the background, one transaction for each file.

A stopped or killed job loses nothing. `last_file` says where to go on, and an hourly task resumes a
move that lost its job, for example during a deployment.
"""

import time

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, now_datetime
from frappe.utils.background_jobs import is_job_enqueued

from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import get_storage

MOVE = "FileMoor Move"
ACTIVE = ("Queued", "Running", "Stopping")
PROGRESS_FIELDS = ["name", "from_storage", "to_storage", "status", "total", "moved", "failed"]
BATCH_SIZE = 100
# The job then hands over to a new one, so it does not hold a worker for hours.
MAX_RUN_SECONDS = 20 * 60
JOB_TIMEOUT = 2 * 60 * 60
# So many failures in a row mean that the storage is down, not that the files are bad.
MAX_FAILURES_IN_A_ROW = 10
MAX_ERROR_LINES = 50


class FileMoorMove(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		errors: DF.SmallText | None
		failed: DF.Int
		file_doctype: DF.Link | None
		finished_on: DF.Datetime | None
		folder: DF.Link | None
		from_storage: DF.Link | None
		job: DF.Data | None
		last_file: DF.Data | None
		moved: DF.Int
		older_than_days: DF.Int
		status: DF.Literal["Queued", "Running", "Stopping", "Stopped", "Done", "Failed"]
		to_storage: DF.Link | None
		total: DF.Int
	# end: auto-generated types

	def validate(self):
		if (self.from_storage or None) == (self.to_storage or None):
			frappe.throw(_("Select two different places."), title=_("Nothing to Move"))
		for storage in [name for name in (self.from_storage, self.to_storage) if name]:
			get_storage(storage).ensure_enabled()

	def before_insert(self):
		self.status = "Queued"
		self.total = self.count_files()
		if not self.total:
			frappe.throw(_("No files match."), title=_("Nothing to Move"))

	def after_insert(self):
		self.enqueue()

	def on_trash(self):
		if self.status in ACTIVE:
			frappe.throw(_("Stop this move first."), title=_("Move Is Running"))

	def enqueue(self) -> None:
		job = f"filemoor-move-{frappe.generate_hash(length=10)}"
		self.db_set("job", job, update_modified=False)
		frappe.enqueue(
			run_move,
			queue="long",
			timeout=JOB_TIMEOUT,
			job_id=job,
			enqueue_after_commit=True,
			move=self.name,
			job=job,
		)

	def count_files(self) -> int:
		file = frappe.qb.DocType("File")
		return self.build_query(file).select(frappe.query_builder.functions.Count("*")).run()[0][0]

	def get_next_files(self) -> list[str]:
		file = frappe.qb.DocType("File")
		query = self.build_query(file).select(file.name).where(file.name > (self.last_file or ""))
		return query.orderby(file.name).limit(BATCH_SIZE).run(pluck=True)

	def build_query(self, file):
		query = frappe.qb.from_(file).where(file.is_folder == 0)
		if self.from_storage:
			query = query.where((file.filemoor_storage == self.from_storage) & (file.filemoor_key != ""))
		else:
			query = query.where(
				(file.filemoor_key.isnull() | (file.filemoor_key == ""))
				& (file.file_url.like("/files/%") | file.file_url.like("/private/files/%"))
			)
		if self.folder:
			query = query.where(file.folder.isin(get_folder_tree(self.folder)))
		if self.file_doctype:
			query = query.where(file.attached_to_doctype == self.file_doctype)
		if self.older_than_days:
			query = query.where(file.creation < add_days(now_datetime(), -self.older_than_days))
		if self.to_storage and (ignored := get_storage(self.to_storage).get_ignored_doctypes()):
			query = query.where(
				file.attached_to_doctype.isnull() | file.attached_to_doctype.notin(sorted(ignored))
			)
		return query

	def run(self) -> None:
		deadline = time.monotonic() + MAX_RUN_SECONDS
		failures_in_a_row = 0
		while names := self.get_next_files():
			for name in names:
				if self.should_stop():
					return self.finish("Stopped")
				if time.monotonic() > deadline:
					self.enqueue()
					return save_progress()
				failures_in_a_row = 0 if self.move_file(name) else failures_in_a_row + 1
				if failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
					return self.finish("Failed")
		self.finish("Done")

	def should_stop(self) -> bool:
		return frappe.db.get_value(MOVE, self.name, "status") == "Stopping"

	def move_file(self, name: str) -> bool:
		problem = None
		moved = 0
		try:
			moved = self.move_with_copies(name)
		except Exception as error:
			# Also removes a half-made copy from the target
			frappe.db.rollback()
			frappe.clear_messages()
			problem = f"{name}: {frappe.utils.strip_html(str(error))[:300]}"
		values = {"last_file": name, "moved": self.moved + moved}
		if problem:
			values["failed"] = self.failed + 1
			if (self.errors or "").count("\n") < MAX_ERROR_LINES:
				values["errors"] = f"{self.errors or ''}{problem}\n"
		self.db_set(values, update_modified=False)
		save_progress()
		return not problem

	def move_with_copies(self, name: str) -> int:
		"""The number of File records that moved. 0 if the file went along with an earlier copy."""
		if not frappe.db.exists("File", name):
			return 0
		file = frappe.get_doc("File", name)
		if (file.filemoor_storage or None) != (self.from_storage or None):
			return 0
		file.filemoor_storage = self.to_storage
		file.flags.ignore_version = True
		file.save(ignore_permissions=True)
		return 1 + cint(file.flags.filemoor_copies)

	def finish(self, status: str) -> None:
		self.db_set({"status": status, "finished_on": now_datetime()})
		save_progress()


@frappe.whitelist(methods=["POST"])
def count_files(values: str | dict) -> int:
	frappe.only_for("System Manager")
	return make_move(values).count_files()


@frappe.whitelist(methods=["POST"])
def start_move(values: str | dict) -> str:
	frappe.only_for("System Manager")
	# The DocType has no create right, because only this method may start a move
	return make_move(values).insert(ignore_permissions=True).name


@frappe.whitelist(methods=["POST"])
def stop_move(name: str) -> None:
	frappe.only_for("System Manager")
	move = frappe.get_doc(MOVE, name)
	if move.status not in ACTIVE:
		return
	is_running = move.job and is_job_enqueued(move.job)
	move.db_set("status", "Stopping" if is_running else "Stopped")


@frappe.whitelist(methods=["GET"])
def get_active_moves() -> list[dict]:
	frappe.only_for("System Manager")
	return frappe.get_all(MOVE, {"status": ("in", ACTIVE)}, PROGRESS_FIELDS, order_by="creation")


def make_move(values: str | dict) -> FileMoorMove:
	values = frappe.parse_json(values)
	fields = ("from_storage", "to_storage", "folder", "file_doctype")
	return frappe.get_doc(
		{
			"doctype": MOVE,
			**{field: str(values.get(field) or "") or None for field in fields},
			"older_than_days": max(cint(values.get("older_than_days")), 0),
		}
	)


def run_move(move: str, job: str) -> None:
	doc = frappe.get_doc(MOVE, move)
	if doc.job != job or doc.status not in ACTIVE:
		return  # another job took over
	if doc.status == "Queued":
		doc.db_set("status", "Running")
		save_progress()
	doc.run()


def resume_moves() -> None:
	"""Hourly. Go on with moves whose job is gone."""
	for name in frappe.get_all(MOVE, {"status": ("in", ACTIVE)}, pluck="name"):
		move = frappe.get_doc(MOVE, name)
		if not (move.job and is_job_enqueued(move.job)):
			move.enqueue()


def archive_old_files() -> None:
	"""Daily. Move old files to the archive storage of each storage that has one."""
	storages = frappe.get_all(
		"FileMoor Storage",
		{"enabled": 1, "archive_after_days": (">", 0), "archive_storage": ("is", "set")},
		["name", "archive_storage", "archive_after_days"],
	)
	for storage in storages:
		if frappe.db.exists(MOVE, {"from_storage": storage.name, "status": ("in", ACTIVE)}):
			continue
		if not frappe.db.get_value("FileMoor Storage", storage.archive_storage, "enabled"):
			continue
		move = make_move(
			{
				"from_storage": storage.name,
				"to_storage": storage.archive_storage,
				"older_than_days": storage.archive_after_days,
			}
		)
		if move.count_files():
			move.insert(ignore_permissions=True)


def get_folder_tree(folder: str) -> list[str]:
	folders = frappe.get_all("File", {"is_folder": 1}, pluck="name")
	return [name for name in folders if name == folder or name.startswith(f"{folder}/")] or [folder]


def save_progress() -> None:
	"""Each file is a transaction of its own, so a later failure cannot undo a finished move."""
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
