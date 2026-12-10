# Lost and Found Business Logic Fixes

## Goal

Close the workflow gaps identified in the project review while keeping the Django app understandable for a beginner project.

## Plan

1. Add a staff role record, configurable retention period, custody events, completed handovers, and disposal records. Create a migration that preserves existing data.
2. Require both private answers before a claim can be submitted. Prevent staff from creating or directly editing claims, and allow approval only for verified claims.
3. Keep found-item title, description, and photos private in pages, search, and file URLs; enforce the configured college email domain at signup; divide Django Admin access between security staff and campus administrators.
4. Add admin workflows to record custody movements, complete a supervised handover with a signature or proof photo, close a linked lost report, and dispose of eligible unclaimed found items after the retention period.
5. Improve match ranking with nearby campus locations and a lightweight image hash, show broad match reasons, update guidance, and run Django system and migration checks (no automated tests per workspace instruction).

## Rules

- A claim must pass both private questions before it enters the review queue.
- Only a verified pending claim can be approved. Approval reserves the found item and rejects competing pending claims.
- A found-item description and photo stay hidden from the public; the reporter and authorized staff can see them.
- A handover requires an approved claim, a security/campus administrator, and either a typed recipient confirmation or proof photo. Completing it marks the item returned and adds a custody event.
- Only an open found item past the configured retention age can be disposed. Disposal closes the report and adds a custody event.
- The default student email domain is configurable in `.env` so the college can set its authoritative domain.
