# Support runbook (upload to the Meko datapack knowledge base)
Upload this file in the Meko portal (Datapack > Knowledge base) so
`knowledgebase_search` can answer first-time tickets from governed docs.

## Login and session issues
Session cookie rejected after a password reset: clear the stale session
cookie and reissue it with SameSite=Lax, then ask the user to sign in again.

## Billing documents
Invoice PDF downloads as a blank page in Chrome: disable the PDF viewer
extension and serve the file with a Content-Disposition attachment header.

## API limits
Bulk export hitting the API rate limit (429): page the export at 500 rows
and respect the Retry-After header instead of retrying immediately.
