# Stack: react (React + TypeScript web — admin panel / dashboard / web chat)

## Toolchain
| Step | Command (inside the tier) |
|------|------|
| install | `npm ci` |
| lint | `npm run lint` |
| typecheck | `npx tsc --noEmit` |
| test | `npm test` (vitest + Testing Library) |
| run (dev) | `npm run dev` |
| build | `npm run build` |

## Architecture conventions
- Feature folders: `src/features/<feature>/{components,hooks,api,types}`; shared UI in `src/components/ui`.
- Server state via a query library (TanStack Query or equivalent); local UI state stays local.
- API client typed from the backend contract in the DESIGN; no ad-hoc fetches in components.
- Accessibility: semantic elements, labels, keyboard navigation, visible focus.
- For UI design work, the `ui-ux-pro-max` / `frontend-design` skills may be used for visual direction.

## Testing
- Testing Library, test behavior not implementation; MSW for network; names cite ACs.

## Implement checklist
- [ ] Loading, empty, and error states for every async view
- [ ] Forms validated client-side and errors shown inline
- [ ] lint, tsc, test, build green

## Review checklist
- [ ] Scope matches the TASK
- [ ] No unnecessary re-renders from unstable props/inline objects in hot lists
- [ ] No secrets in the bundle (only public env vars)
- [ ] a11y basics hold
