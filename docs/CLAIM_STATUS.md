# Claim-status convention

OpenHouse documentation uses these labels consistently:

- **Implemented**: reachable from a real application path, performs the described
  effect, and has automated test evidence.
- **Partial**: useful behavior exists, but coverage, integration, persistence, or
  verification is incomplete.
- **Experimental**: implemented behind explicit opt-in, with reliability or
  compatibility still being evaluated.
- **Standalone**: present in the repository but not part of the active OpenHouse
  runtime path.
- **Planned**: design intent only; not advertised as working behavior.
- **Unsupported**: detected or represented, but no working execution path is
  provided.

Catalogued, enabled, and actively monitored are not synonyms. A source becomes
actively monitored only when a deployment selects it and emits successful crawl
events.
