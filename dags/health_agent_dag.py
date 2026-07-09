"""
Airflow DAG — Project Health Agent
Runs every Monday at 09:00, generates report and delivers via email/Slack.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator

from config.settings import BASE_DIR, OUTPUT_DIR
from src.csv_parser import parse_projects
from src.weekly_rag_agent import run_batch_analysis
from src.xlsx_writer import write as write_xlsx
from src.delivery import deliver_report

default_args = {
    "owner": "zycus-pmo",
    "depends_on_past": False,
    "email_on_failure": True,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}


def run_analysis(**kwargs):
    csv_path = BASE_DIR / "data/sample_projects.csv"
    projects = parse_projects(str(csv_path))
    results = run_batch_analysis(projects)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"weekly_{ts}.json"
    json_path.write_text(json.dumps(results, indent=2))

    xlsx_path = OUTPUT_DIR / f"report_{ts}.xlsx"
    write_xlsx(results, str(xlsx_path))

    kwargs["ti"].xcom_push(key="results", value=results)
    kwargs["ti"].xcom_push(key="xlsx_path", value=str(xlsx_path))
    return str(json_path)


def send_delivery(**kwargs):
    ti = kwargs["ti"]
    results = ti.xcom_pull(key="results", task_ids="run_analysis")
    xlsx_path = ti.xcom_pull(key="xlsx_path", task_ids="run_analysis")
    if results:
        deliver_report(results, xlsx_path=xlsx_path)


with DAG(
    dag_id="project_health_agent",
    default_args=default_args,
    description="Weekly project health RAG analysis",
    schedule="0 9 * * 1",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["zycus", "health", "rag"],
) as dag:
    run_task = PythonOperator(
        task_id="run_analysis",
        python_callable=run_analysis,
        provide_context=True,
    )
    deliver_task = PythonOperator(
        task_id="send_delivery",
        python_callable=send_delivery,
        provide_context=True,
    )
    run_task >> deliver_task
