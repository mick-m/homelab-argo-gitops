# Applies rules.yaml to Paperless's database. Run with
#   python3 manage.py shell < apply_rules.py
# (by the paperless-rules Job). Idempotent: by name, create or update; never
# deletes anything that is not in the file. Written against Paperless 3.4.1
# models (documents.models: MatchingModel, Workflow, WorkflowTrigger,
# WorkflowAction; paperless_mail.models: MailRule).
import os
import yaml
from django.db import transaction
from documents.models import (Correspondent, CustomField, DocumentType, MatchingModel, Tag,
                              Workflow, WorkflowAction, WorkflowTrigger)
from paperless_mail.models import MailAccount, MailRule

RULES = os.environ.get("PAPERLESS_RULES_FILE", "/usr/src/paperless/scripts/rules.yaml")
ALGO = {"none": MatchingModel.MATCH_NONE, "any": MatchingModel.MATCH_ANY,
        "all": MatchingModel.MATCH_ALL, "exact": MatchingModel.MATCH_LITERAL,
        "regex": MatchingModel.MATCH_REGEX, "fuzzy": MatchingModel.MATCH_FUZZY,
        "auto": MatchingModel.MATCH_AUTO}
log = []


def ensure(model, spec):
    """Create or update one MatchingModel by name; returns the object."""
    obj, created = model.objects.get_or_create(name=spec["name"])
    want = {"matching_algorithm": ALGO[spec.get("matching", "none")],
            "match": spec.get("match", ""), "is_insensitive": True}
    changed = [k for k, v in want.items() if getattr(obj, k) != v]
    for k in changed:
        setattr(obj, k, want[k])
    if created or changed:
        obj.save()
        log.append(f"{'created' if created else 'updated'} {model.__name__} {obj.name}"
                   + (f" ({', '.join(changed)})" if changed and not created else ""))
    return obj


def by_name(model, name):
    if name is None:
        return None
    return model.objects.get(name=name)


with open(RULES) as f:
    rules = yaml.safe_load(f)

with transaction.atomic():
    for spec in rules.get("document_types", []):
        ensure(DocumentType, spec)
    for spec in rules.get("tags", []):
        ensure(Tag, spec)
    for spec in rules.get("correspondents", []):
        ensure(Correspondent, spec)
    for spec in rules.get("custom_fields", []):
        cf, created = CustomField.objects.get_or_create(name=spec["name"], defaults={"data_type": spec["type"]})
        if cf.data_type != spec["type"]:
            # Changing a field's type would orphan its stored values; refuse.
            raise SystemExit(f"custom field {cf.name} is {cf.data_type} in Paperless, {spec['type']} in rules.yaml")
        if spec["type"] == "monetary" and (cf.extra_data or {}).get("default_currency") != "EUR":
            cf.extra_data = {**(cf.extra_data or {}), "default_currency": "EUR"}
            cf.save()
            if not created:
                log.append(f"updated CustomField {cf.name} (currency)")
        if created:
            log.append(f"created CustomField {cf.name}")

    for wf in rules.get("workflows", []):
        when, act = wf.get("when", {}), wf.get("set", {})
        pattern = when.get("content") or when.get("content_regex") or ""
        if len(pattern) > 256:  # WorkflowTrigger.match is varchar(256): fail clearly, before any change
            raise SystemExit(f"workflow {wf['name']}: match pattern is {len(pattern)} characters, "
                             "Paperless allows 256")
        w, created = Workflow.objects.get_or_create(name=wf["name"], defaults={"order": wf.get("order", 0)})
        w.order, w.enabled = wf.get("order", 0), wf.get("enabled", True)
        w.save()
        # Triggers and actions belong to the workflow: replace them with the file's.
        for t in w.triggers.all():
            t.delete()
        for a in w.actions.all():
            a.delete()
        trig = WorkflowTrigger.objects.create(
            type=WorkflowTrigger.WorkflowTriggerType.DOCUMENT_ADDED,
            filter_filename=when.get("filename"),
            filter_has_correspondent=by_name(Correspondent, when.get("correspondent")),
            filter_has_document_type=by_name(DocumentType, when.get("document_type")),
            # when.content: the text must contain this phrase (exact match);
            # when.content_regex: the text must match this regular expression.
            matching_algorithm=(WorkflowTrigger.WorkflowTriggerMatching.LITERAL if when.get("content")
                                else WorkflowTrigger.WorkflowTriggerMatching.REGEX if when.get("content_regex")
                                else WorkflowTrigger.WorkflowTriggerMatching.NONE),
            match=when.get("content") or when.get("content_regex") or "",
            is_insensitive=True,
        )
        action = WorkflowAction.objects.create(
            type=WorkflowAction.WorkflowActionType.ASSIGNMENT,
            assign_title=act.get("title"),
            assign_document_type=by_name(DocumentType, act.get("document_type")),
            assign_correspondent=by_name(Correspondent, act.get("correspondent")),
        )
        action.assign_tags.set([by_name(Tag, n) for n in act.get("tags", [])])
        w.triggers.set([trig])
        w.actions.set([action])
        log.append(f"{'created' if created else 'applied'} workflow {w.name}")

# Mail rules. The mail ACCOUNT (server, user, app password) is created by Mick in
# the UI and never kept here; a rule names it. Without that account (staging) the
# rule is skipped and logged, so staging never fetches mail. Attachments only; titles and correspondents come from the
# workflows, as for any other import.
MAIL_ACTION = {"delete": MailRule.MailAction.DELETE, "move": MailRule.MailAction.MOVE,
               "mark_read": MailRule.MailAction.MARK_READ, "flag": MailRule.MailAction.FLAG,
               "tag": MailRule.MailAction.TAG}
with transaction.atomic():
    for spec in rules.get("mail_rules", []):
        account = MailAccount.objects.filter(name=spec["account"]).first()
        if account is None:  # staging has no mail account, on purpose: skip, don't fail
            log.append(f"skipped MailRule {spec['name']} (no mail account {spec['account']!r})")
            continue
        fields = dict(
            account=account, order=spec.get("order", 0), enabled=spec.get("enabled", True),
            folder=spec.get("folder", "INBOX"),
            filter_from=spec.get("from"), filter_subject=spec.get("subject"),
            filter_attachment_filename_include=spec.get("attachment", "*.pdf"),
            maximum_age=spec.get("max_age_days", 30),
            attachment_type=MailRule.AttachmentProcessing.ATTACHMENTS_ONLY,
            consumption_scope=MailRule.ConsumptionScope.ATTACHMENTS_ONLY,
            action=MAIL_ACTION[spec.get("action", "tag")], action_parameter=spec.get("action_parameter"),
            assign_title_from=MailRule.TitleSource.FROM_FILENAME,      # post_consume.py sets titles
            # A rule may set the correspondent and type itself (Stripe receipts: same
            # layout for every company); otherwise the workflows do it.
            assign_correspondent_from=(MailRule.CorrespondentSource.FROM_CUSTOM if spec.get("correspondent")
                                       else MailRule.CorrespondentSource.FROM_NOTHING),
            assign_correspondent=by_name(Correspondent, spec.get("correspondent")),
            assign_document_type=by_name(DocumentType, spec.get("document_type")),
        )
        rule, created = MailRule.objects.get_or_create(name=spec["name"], defaults=fields)
        changed = [k for k, v in fields.items() if getattr(rule, k) != v]
        for k in changed:
            setattr(rule, k, fields[k])
        if changed:
            rule.save()
        tags = [by_name(Tag, n) for n in spec.get("tags", [])]
        if set(rule.assign_tags.all()) != set(tags):
            rule.assign_tags.set(tags)
            changed.append("assign_tags")
        if created:
            log.append(f"created MailRule {rule.name}")
        elif changed:
            log.append(f"updated MailRule {rule.name} ({', '.join(changed)})")

# Read-only users (see "readers" in rules.yaml). View permissions only, on the group;
# the users get no password, no staff/superuser flag and no permissions of their own.
READ_PERMS = ["view_document", "view_correspondent", "view_documenttype", "view_tag",
              "view_customfield", "view_note", "view_storagepath"]
readers = rules.get("readers")
granted = []
if readers:
    from django.contrib.auth.models import Group, Permission, User
    from documents.models import Document
    from guardian.models import GroupObjectPermission, UserObjectPermission
    from guardian.shortcuts import assign_perm

    with transaction.atomic():
        group, created = Group.objects.get_or_create(name=readers["group"])
        perms = list(Permission.objects.filter(content_type__app_label="documents", codename__in=READ_PERMS))
        if set(group.permissions.all()) != set(perms):
            group.permissions.set(perms)
            log.append(f"{'created' if created else 'updated'} group {group.name} "
                       f"({', '.join(sorted(p.codename for p in perms))})")
        for name in readers.get("users", []):
            user, created = User.objects.get_or_create(username=name, defaults={"is_active": True})
            fixed = []
            if created or user.has_usable_password():
                user.set_unusable_password()
                fixed.append("no password")
            if user.is_staff or user.is_superuser:
                user.is_staff = user.is_superuser = False
                fixed.append("not staff or superuser")
            if fixed:
                user.save()
            if user.user_permissions.exists():
                user.user_permissions.clear()
                fixed.append("own permissions removed")
            if not user.groups.filter(pk=group.pk).exists() or user.groups.count() != 1:
                user.groups.set([group])
                fixed.append(f"only in group {group.name}")
            if created or fixed:
                log.append(f"{'created' if created else 'updated'} reader {name} ({', '.join(fixed)})")

        # Anything with an owner is hidden from everyone else: documents uploaded in the UI,
        # and senders, types and tags created in the UI before they were managed here. Let
        # the group see each one, or a reader finds documents with no sender or type, and
        # no sender called Flogas (2026-12-01).
        from documents.models import StoragePath
        for model in (Document, Correspondent, DocumentType, Tag, CustomField, StoragePath):
            if not any(f.name == "owner" for f in model._meta.get_fields()):
                continue  # (custom fields have no owner in 3.4: always visible)
            perm = Permission.objects.get(content_type__app_label="documents",
                                          codename=f"view_{model._meta.model_name}")
            have = set(GroupObjectPermission.objects.filter(group=group, permission=perm)
                       .values_list("object_pk", flat=True))
            new = [o for o in model.objects.exclude(owner=None).only("pk") if str(o.pk) not in have]
            for o in new:
                assign_perm(perm, group, o)
            if model is Document:
                granted = [o.pk for o in new]
                # Full-text search only honours permissions given to a user directly, not
                # through a group (its index stores viewer user ids): give each reader view
                # on owned documents too, or search misses them (2026-12-01: no "BER" hits).
                for user in User.objects.filter(username__in=readers.get("users", [])):
                    have_u = set(UserObjectPermission.objects.filter(user=user, permission=perm)
                                 .values_list("object_pk", flat=True))
                    for o in Document.objects.exclude(owner=None).only("pk"):
                        if str(o.pk) not in have_u:
                            assign_perm(perm, user, o)
                            granted.append(o.pk)
                granted = sorted(set(granted))
            elif new:
                log.append(f"group {group.name} may now view {len(new)} owned {model._meta.verbose_name_plural}")
    if granted:
        log.append(f"readers may now view {len(granted)} owned documents (search index refreshed)")
        try:  # the search index stores who may see each document: refresh those
            from documents.search import get_backend
            backend = get_backend()
            for doc in Document.objects.filter(pk__in=granted):
                backend.add_or_update(doc)
        except Exception as e:  # noqa: BLE001
            log.append(f"search index not updated for the newly visible documents: {e}")

print("paperless-rules: " + ("; ".join(log) if log else "nothing to change"))
