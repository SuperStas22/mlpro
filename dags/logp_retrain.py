"""Плановое переобучение logP: validate → train → gate → rollout."""

from datetime import UTC, datetime

from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from airflow.sdk import CronTriggerTimetable, Param, dag, task
from kubernetes.client import models as k8s

PULL = "uv run --no-sync dvc pull -r cluster data/logP-14000.csv && "
MLFLOW = {"MLFLOW_TRACKING_URI": "http://mlflow.mlops:5000"}
COMMON = {
    "namespace": "mlops",
    "in_cluster": True,
    "image": "{{ var.value.logp_image }}",
    "image_pull_policy": "IfNotPresent",
    "get_logs": True,
    "on_finish_action": "delete_pod",
}


def s3_credentials() -> list:
    return [k8s.V1EnvFromSource(secret_ref=k8s.V1SecretEnvSource(name="s3-credentials"))]


@dag(
    schedule=CronTriggerTimetable("0 3 * * *", timezone="Europe/Moscow"),
    catchup=False,
    params={"max_iter": Param(300, type="integer", minimum=20, maximum=1000, description="число boosting-итераций")},
    tags=["logp"],
)
def logp_retrain():
    validate = KubernetesPodOperator(
        task_id="validate",
        name="logp-validate",
        env_vars=MLFLOW,
        env_from=s3_credentials(),
        cmds=["sh", "-c", PULL + "uv run --no-sync python -m logp.data"],
        **COMMON,
    )

    train = KubernetesPodOperator(
        task_id="train",
        name="logp-train",
        env_vars={
            **MLFLOW,
            "MAX_ITER": "{{ params.max_iter }}",
            "TRAINING_IMAGE": "{{ var.value.logp_image }}",
        },
        env_from=s3_credentials(),
        do_xcom_push=True,
        cmds=["sh", "-c", PULL + "uv run --no-sync python -m logp.train"],
        **COMMON,
    )

    @task.short_circuit
    def promoted(result: dict) -> bool:
        print(
            f"Версия {result['version']}, MAE {result['mae']}, "
            f"champion до запуска {result['champion_before']}, promoted={result['promoted']}"
        )
        return result["promoted"]

    @task
    def rollout():
        from kubernetes import client, config

        config.load_incluster_config()
        restarted_at = datetime.now(UTC).isoformat()
        client.AppsV1Api().patch_namespaced_deployment(
            "logp-service",
            "default",
            {"spec": {"template": {"metadata": {"annotations": {"kubectl.kubernetes.io/restartedAt": restarted_at}}}}},
        )
        print("logp-service перезапущен", restarted_at)

    validate >> train
    promoted(train.output) >> rollout()


logp_retrain()
