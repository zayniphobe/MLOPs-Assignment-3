import os
from pathlib import Path

from kfp import compiler, dsl

IMAGE = os.environ.get(
    "BTC_COMPONENT_IMAGE", "ghcr.io/zayniphobe/mlops-assignment-3:part-c"
)
COMMAND = ["python", "-m", "src.pipeline_steps", "--executor-input", "{{$}}"]


@dsl.container_component
def ingest(raw: dsl.Output[dsl.Dataset]):
    return dsl.ContainerSpec(image=IMAGE, command=COMMAND, args=["fetch", raw.path])


@dsl.container_component
def engineer(raw: dsl.Input[dsl.Dataset], features: dsl.Output[dsl.Dataset]):
    return dsl.ContainerSpec(
        image=IMAGE, command=COMMAND, args=["features", raw.path, features.path]
    )


@dsl.container_component
def retrain(
    features: dsl.Input[dsl.Dataset], model: dsl.Output[dsl.Model], max_mape: float
):
    return dsl.ContainerSpec(
        image=IMAGE,
        command=COMMAND,
        args=["train", features.path, model.path, "--max-mape", max_mape],
    )


@dsl.pipeline(name="bitcoin forecast training")
def btc_forecast(max_mape: float = 15.0) -> dsl.Model:
    raw = ingest().set_caching_options(False)
    features = engineer(raw=raw.outputs["raw"])
    model = retrain(features=features.outputs["features"], max_mape=max_mape)
    return model.outputs["model"]


if __name__ == "__main__":
    compiler.Compiler().compile(
        btc_forecast, package_path=str(Path(__file__).with_suffix(".yaml"))
    )
