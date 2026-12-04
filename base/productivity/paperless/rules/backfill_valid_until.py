# One-off: set "Valid until" on documents filed before post_consume.py did (2026-12-04).
# Run in the Paperless pod; prints what it would set and writes nothing unless APPLY=1:
#   kubectl -n productivity exec -i deploy/paperless -c paperless -- su paperless -s /bin/sh -c \
#     'cd /usr/src/paperless/src && python3 manage.py shell < /usr/src/paperless/scripts/backfill_valid_until.py'
#   ... same with: -c 'cd /usr/src/paperless/src && APPLY=1 python3 manage.py shell < ...'
import os
import runpy

from documents.models import Document

pc = runpy.run_path("/usr/src/paperless/scripts/post_consume.py")  # DOCUMENT_ID unset: defines only
apply = os.environ.get("APPLY") == "1"
kinds = ("Insurance", "Certificate", "ID document", "Warranty")
n = 0
for doc in Document.objects.select_related("correspondent", "document_type").order_by("created"):
    doctype = doc.document_type.name if doc.document_type else ""
    if doctype not in kinds and "valid until" not in (doc.content or "").lower():
        continue
    name = doc.correspondent.name if doc.correspondent else ""
    found = pc["valid_until"](name, doctype, doc.title, doc.created, doc.content)
    print(f"{doc.pk:>5}  {doc.created}  {doctype:<12} {name[:18]:<18} {doc.title[:60]:<60} -> "
          f"{found.get('Valid until', '(none found)')}")
    if apply and found:
        pc["set_fields"](doc, found)
        n += 1
print(f"{'set' if apply else 'would set (dry run; APPLY=1 to write)'}: {n if apply else 'see above'}")
