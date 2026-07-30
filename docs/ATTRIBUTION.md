# Attribution and adapted patterns

OpenHouse is derived from Flathunter, whose repository and code are distributed
under the GNU Affero General Public License v3.0. OpenHouse retains the same
canonical license.

The current repository includes original and adapted work across portal crawlers,
Berlin source cataloguing, AI/managed fallbacks, filtering, notifications, security
hardening, and operational reliability. Commit history is retained so those changes
remain attributable.

`openhouse/bot_events.py` explicitly records that its typed, namespaced event pattern
was adapted from `claw-code-parity`. The implementation was rewritten in Python and
is used as process-local telemetry. It is not presented as a novel event-sourcing
architecture.

When adding externally adapted code, maintainers must record the source, relevant
license, what was copied or rewritten, and how it is integrated.
