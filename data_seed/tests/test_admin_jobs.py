import pytest

from seed.admin.jobs import Busy, JobError, JobManager, build_argv


def test_banking_run_argv_is_built_from_validated_params():
    argv, _ = build_argv("banking_run", {"profile": "medium", "seed": 7, "as_of_date": "2026-11-06"})
    assert argv == ["run", "--profile", "medium", "--seed", "7", "--as-of-date", "2026-11-06"]


@pytest.mark.parametrize("params", [{"profile": "huge"}, {"seed": -1}, {"seed": True}, {"seed": "1; rm -rf /"},
                                    {"as_of_date": "tomorrow"}])
def test_banking_run_rejects_bad_params(params):
    with pytest.raises(JobError):
        build_argv("banking_run", params)


def test_delete_requires_exact_confirmation_and_safe_run_id():
    ok, _ = build_argv("delete_run", {"run_id": "small-n100-seed42", "confirm": "small-n100-seed42"})
    assert ok[:2] == ["reset-run", "--run-id"] and "--yes-delete-run" in ok
    with pytest.raises(JobError):
        build_argv("delete_run", {"run_id": "small-n100-seed42", "confirm": "nope"})
    with pytest.raises(JobError):
        build_argv("delete_run", {"run_id": "../x --yes", "confirm": "../x --yes"})


def test_product_catalogue_job_runs_the_existing_cli_and_takes_no_free_text():
    argv, summary = build_argv("products_seed", {"anything": "; rm -rf /"})
    assert argv == ["seed-products"] and "product" in summary.lower()


def test_unknown_action_rejected():
    with pytest.raises(JobError):
        build_argv("shell", {})


def test_only_one_job_at_a_time(monkeypatch):
    m = JobManager()
    monkeypatch.setattr(m, "_run", lambda job, argv: None)  # job stays "running"
    m.start("policies_seed", {}, "u")
    with pytest.raises(Busy):
        m.start("policies_seed", {}, "u")


# ------------------------------------------------------------------ service jobs (delinquency sync, collections cases)
from pathlib import Path

from seed.admin import jobs

RID = "small-n100-seed42-20261106"
ENV = {"JWT_SECRET_KEY": "x" * 40, "DELINQUENCY_DATABASE_URL": "postgresql+psycopg://d@h/db", "DELINQUENCY_BANKING_DATABASE_URL": "postgresql+psycopg://r@h/db",
       "DELINQUENCY_INTERNAL_IDENTITIES": "{}", "COLLECTIONS_DATABASE_URL": "postgresql+psycopg://c@h/db", "BANKING_RUN_ID": RID,
       "DATABASE_URL": "postgresql://seed_owner:secret@h/db", "AWS_SES_PASSWORD": "never-leak-me"}


@pytest.fixture
def svc(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(jobs, "_service_python", lambda name: f"/venv/{name}/python")


def test_delinquency_sync_derives_date_from_run_and_uses_a_clean_env(svc):
    steps, summary = jobs.build_job("delinquency_sync", {"run_id": RID})
    assert len(steps) == 1 and steps[0].cmd == ["/venv/delinquency-service/python", "-m", "app.cli", "sync", "2026-11-06"]
    assert steps[0].cwd.name == "delinquency-service" and "2026-11-06" in summary
    env = steps[0].env
    assert env["DATABASE_URL"] == ENV["DELINQUENCY_DATABASE_URL"] and env["BANKING_RUN_ID"] == RID
    # The seeder's own (owner) credentials and unrelated secrets must never reach a service's process.
    assert "seed_owner" not in str(env) and "AWS_SES_PASSWORD" not in env and "never-leak-me" not in str(env)


def test_collections_job_runs_routing_then_poll(svc):
    steps, _ = jobs.build_job("collections_bootstrap", {"run_id": RID})
    assert [s.cmd[3:] for s in steps] == [["routing", "seed-dev"], ["events", "poll", "--as-of", "2026-11-06"]]
    assert steps[0].env["DATABASE_URL"] == ENV["COLLECTIONS_DATABASE_URL"]


def test_service_jobs_refuse_a_run_the_services_are_not_configured_for(svc):
    with pytest.raises(JobError, match="configured for run"):
        jobs.build_job("delinquency_sync", {"run_id": "medium-n1000-seed42-20261106"})


@pytest.mark.parametrize("bad", [None, "", "../x", "weird-id", "small-n100-seed42-2026110"])
def test_service_jobs_reject_bad_run_ids(svc, bad, monkeypatch):
    monkeypatch.delenv("BANKING_RUN_ID")
    with pytest.raises(JobError):
        jobs.build_job("collections_bootstrap", {"run_id": bad})


def test_missing_settings_are_reported_by_name(svc, monkeypatch):
    monkeypatch.delenv("DELINQUENCY_BANKING_DATABASE_URL")
    with pytest.raises(JobError, match="DELINQUENCY_BANKING_DATABASE_URL"):
        jobs.build_job("delinquency_sync", {"run_id": RID})


def test_multi_step_job_stops_at_first_failure(tmp_path):
    m = JobManager()
    ok = jobs.Step(["python3", "-c", "print('one')"], Path(tmp_path))
    bad = jobs.Step(["python3", "-c", "import sys; print('two'); sys.exit(3)"], Path(tmp_path))
    never = jobs.Step(["python3", "-c", "print('three')"], Path(tmp_path))
    job = jobs.Job("j", "collections_bootstrap", "s", "u")
    m._run(job, [ok, bad, never])
    assert job.status == "failed" and job.exit_code == 3 and "one" in job.log and "two" in job.log and "three" not in job.log


def test_clear_database_needs_the_exact_confirmation_and_a_subject():
    from seed.admin.jobs import JobError, build_job

    with pytest.raises(JobError):
        build_job("clear_database", {"keep_subject": "superadmin"})
    with pytest.raises(JobError):
        build_job("clear_database", {"confirm": "clear", "keep_subject": "superadmin"})
    with pytest.raises(JobError):
        build_job("clear_database", {"confirm": "CLEAR"})
    with pytest.raises(JobError):
        build_job("clear_database", {"confirm": "CLEAR", "keep_subject": "x; rm -rf /"})
    steps, _ = build_job("clear_database", {"confirm": "CLEAR", "keep_subject": "superadmin"})
    assert steps[0].cmd[-3:] == ["--keep-subject", "superadmin", "--yes-clear-database"]


def _configured(monkeypatch, run_id="small-n100-seed42-20261106"):
    monkeypatch.setenv("BANKING_RUN_ID", run_id)
    monkeypatch.setenv("JWT_SECRET_KEY", "k")
    for k in ("DELINQUENCY_DATABASE_URL", "DELINQUENCY_BANKING_DATABASE_URL", "DELINQUENCY_INTERNAL_IDENTITIES", "COLLECTIONS_DATABASE_URL"):
        monkeypatch.setenv(k, "x")
    from seed.admin import jobs

    monkeypatch.setattr(jobs, "_service_python", lambda name: f"/venv/{name}/python")


def test_full_setup_runs_load_sync_and_cases_in_order(monkeypatch):
    from seed.admin.jobs import build_job

    _configured(monkeypatch)
    steps, summary = build_job("full_setup", {})
    assert "small-n100-seed42-20261106" in summary
    assert [s.stage for s in steps] == [0, 1, 2, 3, 4, 4, 5]
    assert steps[0].cmd[3:] == ["identity", "seed", "--demo-users"]
    assert steps[1].cmd[3:] == ["run", "--profile", "small", "--seed", "42", "--as-of-date", "2026-11-06"]
    assert steps[2].cmd[3:] == ["seed-products"]
    assert steps[3].cmd[1:] == ["-m", "app.cli", "sync", "2026-11-06"]
    assert steps[4].cmd[1:] == ["-m", "app.cli", "routing", "seed-dev"]
    assert steps[5].cmd[1:] == ["-m", "app.cli", "events", "poll", "--as-of", "2026-11-06"]
    assert steps[6].cmd[3:] == ["policies", "seed"]


def test_full_setup_can_skip_an_already_loaded_data_set(monkeypatch):
    from seed.admin.jobs import build_job

    _configured(monkeypatch)
    steps, _ = build_job("full_setup", {"skip_load": True})
    assert [s.stage for s in steps] == [0, 2, 3, 4, 4, 5]


def test_full_setup_needs_a_standard_configured_run_and_ignores_client_choices(monkeypatch):
    import pytest

    from seed.admin.jobs import JobError, build_job

    _configured(monkeypatch)
    # the client cannot pick a different data set: only the configured one is ever set up
    steps, _ = build_job("full_setup", {"profile": "large", "seed": 1, "run_id": "evil"})
    assert steps[1].cmd[steps[1].cmd.index("--profile") + 1] == "small"
    monkeypatch.setenv("BANKING_RUN_ID", "")
    with pytest.raises(JobError):
        build_job("full_setup", {})
    monkeypatch.setenv("BANKING_RUN_ID", "custom-n5-seed1-20260101")
    with pytest.raises(JobError):
        build_job("full_setup", {})
    monkeypatch.setenv("BANKING_RUN_ID", "small-n100-seed42-20261106")
    with pytest.raises(JobError):
        build_job("full_setup", {"skip_load": "yes"})


def test_job_reports_its_current_stage(monkeypatch):
    from seed.admin.jobs import Job

    job = Job("1", "full_setup", "x", "u")
    assert job.public(with_log=False)["stage"] is None
    job.stage = 1
    assert job.public()["stage"] == 1
