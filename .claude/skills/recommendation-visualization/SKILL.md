# Skill: recommendation-visualization

## Context
Create a specialized UI section to visualize the "Explainable" part of the recommendation—showing the User why they received a specific movie suggestion.

## Best Practices
- **Explainability**: Don't just show a list. Show the "Reason" (e.g., "Users with similar tastes also liked...").
- **Interactive Elements**: Allow users to click on a "Genre" tag to filter recommendations instantly.
- **Visual Graph Integration**: Use a lightweight library (like `Cytoscape.js` or `ngx-charts`) if the HLD requires a mini-graph view of the recommendation path.

## Implementation Guide
1. Design a "Reasoning" badge for each recommended movie (e.g., "95% Match").
2. Create an interactive "Interest Picker" where users can select favorite genres to refine their collaborative filtering results.
3. Ensure that the recommendation refresh logic is smooth and doesn't cause a full-page reload.