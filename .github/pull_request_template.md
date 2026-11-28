## What this adds
<!-- Screen(s) and problem number, e.g. "identity:register — problem 1" -->

## Checklist
- [ ] Only touched files I own (CONTRIBUTING.md)
- [ ] No changes to `models.py` or migrations
- [ ] Every view has `@role_required`; wrong roles get 403
- [ ] Reception sees no diagnosis or result
- [ ] State changes call `core.audit.log()`
- [ ] Works after `make reset`; `make test` passes
