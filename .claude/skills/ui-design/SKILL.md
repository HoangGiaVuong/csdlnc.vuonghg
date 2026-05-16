---
name: ui-design
description: UI design methodology. Load when producing the UI design section — overall design theme, screen-level UX design (layout, visual hierarchy, interaction patterns), component hierarchy, page-level data and state ownership, routing structure, and protected route strategy.
user-invocable: false
---

## Purpose

The UI design section specifies both the **user experience** and the **component architecture** of the frontend. It must be detailed enough that a frontend writer can implement every screen without making UX judgement calls.

The section has two halves with equal importance:
1. **UX design** — what the user sees, how screens are laid out, how interactions feel
2. **Component architecture** — how the code is structured to deliver that experience

A UI design that only covers component hierarchy without describing the actual user experience is incomplete. A design that describes screens but not data flow is also incomplete. Both halves are required.

---

## Reference material

Consult these resources to calibrate what good UI/UX design looks like:

**UX principles:**
- **Nielsen Norman Group — 10 Usability Heuristics** — https://www.nngroup.com/articles/ten-usability-heuristics/
  Directly applicable: visibility of system status (loading/error/empty states), user control and freedom (cancel, undo, back), consistency and standards, error prevention, and recognition over recall.
- **Laws of UX** — https://lawsofux.com/
  Key laws to apply: Fitts's Law (make targets large enough), Hick's Law (reduce choices), Jakob's Law (follow conventions users already know), Miller's Law (chunk information).

**Visual design:**
- **Material Design 3** — https://m3.material.io/
  Layout principles, component patterns, navigation patterns, and interaction guidelines.
- **Apple Human Interface Guidelines** — https://developer.apple.com/design/human-interface-guidelines/
  Navigation models, visual hierarchy, and how to communicate system state to users.

**Component architecture:**
- **Thinking in React** — https://react.dev/learn/thinking-in-react
- **Presentational and Container Components** — https://medium.com/@dan_abramov/smart-and-dumb-components-7ca2f9a7c7d0

---

## Overall design theme

Before specifying any screen, describe the overall visual design theme. This sets the tone for all implementation and ensures visual consistency. Cover:

| Aspect | What to specify |
|---|---|
| **Visual mood** | The overall feel — e.g. minimal and clean, bold and vibrant, corporate, playful |
| **Color palette** | Primary, secondary, accent, background, surface, and text colors. Provide specific Tailwind classes or hex values. |
| **Typography** | Font family, heading hierarchy (sizes/weights), body text size |
| **Spacing and density** | Compact, comfortable, or spacious. Max content width, card padding, section gaps. |
| **Component style** | Border radius, shadow depth, button variants (filled/outlined/ghost), input style |
| **Feedback patterns** | How success, error, warning, info are communicated (colors, icons, toast vs inline, animation) |

If the developer specifies a design direction, reflect it. If not, choose a sensible default and document it.

---

## Screen-level UX design

**For every page in the app**, describe the user experience — not just what components exist, but how they are arranged and how the user interacts with them. This is the most important part of the UI design.

### Layout description

For each page, describe:

1. **Visual layout** — How the screen is organized spatially. What is at the top, what is the main content area, what is secondary. Use simple layout terms (header → filters bar → content grid, or sidebar + main content, etc.). A brief ASCII sketch or layout diagram is encouraged for complex pages.

2. **Visual hierarchy** — What draws the eye first? What is the primary action on the page? What information is most prominent vs secondary? Ensure the most important content has the most visual weight.

3. **Content organization** — How is information grouped? What goes in cards vs tables vs lists? How are related items visually connected?

### Interaction design

For each page, describe the key user interactions:

1. **Primary action** — What is the main thing the user does on this page? Make it obvious and easy to reach (prominent button, clear CTA).

2. **CRUD flows** — For pages with create/edit/delete:
   - How does create work? (modal, inline form, separate page?)
   - How does edit work? (same modal as create? inline editing?)
   - How does delete work? (confirmation dialog? swipe? button with confirm?)
   - What feedback does the user get after each action? (toast, inline message, list refresh?)

3. **Filtering and navigation** — How does the user find what they need? Where are filters placed? How do sort controls work? Is there search?

4. **Error and edge cases** — What does the user see when:
   - Data is loading (skeleton? spinner? which part of the page?)
   - An operation fails (where does the error appear? can they retry?)
   - There is no data (empty state with guidance on what to do next)
   - A form has validation errors (inline per field, summary at top, or both?)

### Form UX

For every form in the app:

| Aspect | What to specify |
|---|---|
| **Field layout** | Single column, two column, grouped sections? |
| **Validation timing** | On blur, on submit, or real-time? |
| **Error display** | Inline below field, summary at top, or both? |
| **Submit feedback** | Button loading state, success message, redirect? |
| **Cancel/escape** | How does the user abandon the form? What happens to unsaved input? |

### Navigation UX

Describe the navigation experience:
- **Primary navigation** — sidebar, top bar, or bottom tabs? Always visible or collapsible?
- **Current location** — how does the user know which page they are on? (active nav item, breadcrumbs, page title)
- **Navigation flow** — after creating an item, where does the user land? After login? After logout?
- **Mobile adaptation** — how does navigation change on smaller screens?

---

## Design from features, not from convention

Before specifying any component, identify the user interactions and screens required by the application's features. Components and routes are derived from those — not added speculatively.

If no feature requires a screen, the screen is not in the design. If no screen uses a component, the component is not in the design.

---

## Component hierarchy

The UI design produces a named component hierarchy. For every component:
- State its **single responsibility** — one sentence
- Classify it as **container** or **presentational**
- Identify its parent in the hierarchy

### Container vs presentational split

**Container components:**
- Own data fetching (call API endpoints)
- Own state relevant to their subtree
- Determine what to pass down to children
- Do not render UI elements directly — they orchestrate and delegate

**Presentational components:**
- Receive props only
- Contain no data-fetching logic and no side effects
- Are fully determined by their props
- May contain local UI state (e.g. dropdown open/closed) but nothing involving data or business logic

Every component is classified as one or the other. Mixed-responsibility components are not permitted.

---

## Page-level specification

For every page/container component, the design must specify all four:

1. **Data fetched** — which API endpoints it calls; what parameters it passes
2. **State owned** — what state it manages locally; what is derived from fetched data vs stored as state
3. **Props passed down** — what it passes to each child; specific field names, not just "the data"
4. **States handled** — loading (while fetching), error (if fetch fails), empty (if response has no data); all three must be accounted for at every data-fetching component

A page that handles loading and success but not error or empty is an incomplete design.

---

## Routing and navigation

Produce an exhaustive route table. Every route must specify:

| Field | Requirement |
|---|---|
| Path | Full path pattern including any parameters |
| Component | Which page component renders at this path |
| Auth | Public or Protected |
| Purpose | One-line description of what the user sees |

Every route is either public or protected — no unclassified routes.

### Protected route strategy

State explicitly:
- What happens when an unauthenticated user navigates to a protected route (redirect to login, preserve the intended destination)
- How the auth state is checked
- What the protected route wrapper component checks and renders in each case

---

## No implicit decisions

The following must never be left to the frontend writer's judgement:
- The visual layout and hierarchy of each screen
- How the user performs CRUD operations (modal vs page vs inline)
- What feedback the user receives after actions
- Which component is responsible for a given API call
- What state is local vs shared via context
- How loading, error, and empty states are rendered
- Which routes are protected
- How unauthenticated access is handled

If any of these are unresolved in the UI design, the design is incomplete.

---

## Output format

Use tables and bullet points throughout. Avoid prose where a table will do.

- **Design theme** — one table covering color palette, typography, spacing, component style, feedback patterns
- **Route table** — one row per route: path · component · auth · purpose
- **Component hierarchy** — nested bullet list: component name · container/presentational · single-sentence responsibility
- **Per-page spec** — one compact block per page:
  ```
  ### PageName
  Layout: <one-line description>
  Data fetched: <endpoint(s)>
  State owned: <list>
  Props passed: <list>
  States: loading (skeleton/spinner) · error (inline/toast) · empty (message + CTA)
  CRUD: <how create/edit/delete work — one line each>
  ```

No preamble sentences. No trailing summaries. If information fits on one line, put it on one line.
