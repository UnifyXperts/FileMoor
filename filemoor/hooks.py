app_name = "filemoor"
app_title = "FileMoor"
app_publisher = "UnifyXperts"
app_description = (
	"Keep the files of Frappe and ERPNext in your own S3 bucket, with private files kept private"
)
app_email = "support@unifyxperts.com"
app_license = "gpl-3.0"
app_logo_url = "/assets/filemoor/images/logo.svg"

before_uninstall = "filemoor.uninstall.before_uninstall"

app_include_icons = ["/assets/filemoor/icons.svg"]
app_include_js = ["filemoor_upload.bundle.js"]
extend_bootinfo = ["filemoor.filemoor.direct_upload.extend_bootinfo"]

extend_doctype_class = {"File": ["filemoor.filemoor.stored_file.StoredFile"]}

page_renderer = [
	"filemoor.filemoor.serving.StoredFilePage",
	"filemoor.filemoor.serving.OldLinkPage",
]
before_request = ["filemoor.filemoor.serving.redirect_old_private_link"]

doctype_js = {"File": "public/js/file.js"}
doctype_list_js = {"File": "public/js/file_list.js"}

doc_events = {"File": {"before_save": "filemoor.filemoor.transfers.before_save"}}

scheduler_events = {
	"hourly": ["filemoor.filemoor.doctype.filemoor_move.filemoor_move.resume_moves"],
	"daily_long": [
		"filemoor.filemoor.health.check_storages",
		"filemoor.filemoor.doctype.filemoor_move.filemoor_move.archive_old_files",
		"filemoor.filemoor.backups.queue_due_backups",
	],
}

# A finished move must not keep its storage or folder from being deleted.
ignore_links_on_delete = ["FileMoor Move"]
