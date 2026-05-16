# Skill: ui-ux-material-design

## Context
Implement a professional, responsive UI using **Angular Material** and SCSS, following a "Dark Mode" aesthetic common in data-heavy graph applications.

## Best Practices
- **Responsive Layouts**: Use `Flex-Layout` or CSS Grid/Flexbox to ensure the recommendation dashboard works on mobile and desktop.
- **Material Theming**: Use a custom SCSS theme to align the application's colors with the "Graph/Neo4j" brand (e.g., Greens, Teals, and Dark Greys).
- **Component Reusability**: Create a generic `MovieCardComponent` that can be reused in "Search Results," "Trending," and "Personalized Recommendations."

## Implementation Guide
1. Utilize `MatCard`, `MatTable`, and `MatPaginator` for structured data display.
2. Use `MatSnackBar` for toast notifications (e.g., "Rating submitted successfully").
3. Implement a skeletal loader (shimmer effect) while the graph algorithm is calculating results.