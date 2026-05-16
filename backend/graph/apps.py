"""
Django AppConfig for the graph package.

Wires the driver shutdown hook to the process-exit signal so the neo4j
driver is cleanly closed when the Django server stops (HLD §6.4).
"""

from django.apps import AppConfig


class GraphConfig(AppConfig):
    name = "graph"
    verbose_name = "Graph Service"

    def ready(self) -> None:
        import atexit
        from graph.connection import close_driver

        atexit.register(close_driver)
