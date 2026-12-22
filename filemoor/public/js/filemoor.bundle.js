import { SetupPage } from "./filemoor/setup_page.js";
import { BucketPage } from "./filemoor/bucket_page.js";

frappe.provide("filemoor");
Object.assign(filemoor, { SetupPage, BucketPage });
