# Skill: reactive-api-service

## Context
Develop a robust data-fetching layer using `HttpClient` and RxJS to consume the Django REST API endpoints provided by the `backend-writer`.

## Best Practices
- **Type Safety**: Never use `any`. Define strict TypeScript `Interfaces` or `Types` that mirror the Backend's JSON response.
- **Error Handling**: Use the `catchError` operator to handle 401 Unauthorized (JWT expiry) or 500 Server Errors.
- **Unsubscription Management**: Use `takeUntilDestroyed` or the `async` pipe in templates to prevent memory leaks.
- **Interceptors**: Use an `AuthInterceptor` to automatically attach the Bearer JWT token to every outgoing request.

## Implementation Guide
1. Create a `MovieService` that encapsulates all calls related to recommendations.
2. Use `BehaviorSubject` or Signals to share data between components without unnecessary prop-drilling.
3. Implement "Loading" and "Empty State" indicators for all asynchronous data streams.