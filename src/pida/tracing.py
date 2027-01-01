"""Tracing for Track 5 answers.

The agent calls tracer.span(name, span_type, inputs) around the whole answer,
each model call and each tool call. NullTracer does nothing (tests, CI).
MlflowTracer writes MLflow 3 traces to a local store (M3); on Databricks the
same spans would go to the workspace's managed MLflow (designed, not deployed).
"""

from contextlib import contextmanager


class _NullSpan:
    def set_inputs(self, *_):
        pass

    def set_outputs(self, *_):
        pass

    def set_attributes(self, *_):
        pass


class NullTracer:
    @contextmanager
    def span(self, name, span_type, inputs=None):
        yield _NullSpan()

    def last_trace_id(self):
        return None

    def flush(self):
        pass


class MlflowTracer:
    """tracking_uri: e.g. sqlite:///path/mlflow.db (kept out of git)."""

    def __init__(self, tracking_uri, experiment="pida-eval", artifact_dir=None):
        """artifact_dir: where span data goes; without it MLflow writes ./mlruns
        in the current directory (found after the first M3 run)."""
        import mlflow  # deferred: the agents group is optional

        self.mlflow = mlflow
        mlflow.set_tracking_uri(tracking_uri)
        if artifact_dir is not None and mlflow.get_experiment_by_name(experiment) is None:
            mlflow.create_experiment(experiment, artifact_location=f"file://{artifact_dir}")
        mlflow.set_experiment(experiment)

    @contextmanager
    def span(self, name, span_type, inputs=None):
        with self.mlflow.start_span(name=name, span_type=span_type) as s:
            if inputs is not None:
                s.set_inputs(inputs)
            yield s

    def last_trace_id(self):
        return self.mlflow.get_last_active_trace_id()

    def flush(self):
        """Wait for asynchronous trace writes (call before reading traces back)."""
        flush = getattr(self.mlflow, "flush_trace_async_logging", None)
        if flush:
            flush()
