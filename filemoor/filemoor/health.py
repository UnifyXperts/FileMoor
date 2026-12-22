"""Checks each storage every day, so a dead key or an open bucket does not stay unseen."""

import frappe
from frappe import _

from filemoor.filemoor.alerts import send_alert
from filemoor.filemoor.checks import FAIL, StorageCheck, passed, record_check


def check_storages() -> None:
	for name in frappe.get_all("FileMoor Storage", {"enabled": 1, "daily_check": 1}, pluck="name"):
		check_one(name)


def check_one(name: str) -> None:
	storage = frappe.get_doc("FileMoor Storage", name)
	results = StorageCheck(storage).run()
	record_check(name, results)
	if passed(results):
		return
	problems = [f"<b>{row['label']}</b><br>{row['message']}" for row in results if row["status"] == FAIL]
	send_alert(storage, _("Storage {0} failed its daily check").format(name), "<br><br>".join(problems))
