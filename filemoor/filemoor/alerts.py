"""Tells the System Managers when something goes wrong in the background."""

import frappe
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.model.document import Document
from frappe.utils.user import get_system_managers


def send_alert(storage: Document, subject: str, message: str) -> None:
	enqueue_create_notification(
		# Frappe leaves Administrator out of this list, and a small site can have no one else
		get_system_managers(only_email=True) or [frappe.db.get_value("User", "Administrator", "email")],
		{
			"type": "Alert",
			"document_type": storage.doctype,
			"document_name": storage.name,
			"subject": subject,
			"email_content": message,
		},
	)
	recipients = storage.get_alert_emails()
	if not recipients:
		return
	try:
		frappe.sendmail(recipients=recipients, subject=subject, message=message)
	except Exception:
		# A site without an email account must still finish the rest of the task
		frappe.log_error(title="FileMoor could not email an alert", defer_insert=True)
