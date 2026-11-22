import asyncio
import time

from app.services import jobs, pipeline


def test_step_hold_cancels_within_half_second_slice(monkeypatch):
    jobs._jobs.clear()
    jobs._idempotency.clear()

    async def noop(job):
        return None

    monkeypatch.setattr(pipeline, "understand_question", noop)
    monkeypatch.setattr(pipeline, "find_service", noop)
    monkeypatch.setattr(pipeline, "check_evidence", noop)
    monkeypatch.setattr(pipeline, "prepare_answer", noop)
    monkeypatch.setattr(pipeline, "STEP_MIN_MS", 0)
    monkeypatch.setattr(pipeline, "STEP_HOLD_STEP", 3)
    monkeypatch.setattr(pipeline, "STEP_HOLD_MS", 2000)

    async def scenario():
        job = await jobs.create_job(
            question="What do I need for a business permit?",
            ui_language="en",
            client_ip="test",
        )
        started = time.monotonic()
        task = asyncio.create_task(pipeline.run_job(job.id))

        while True:
            current = await jobs.get_job(job.id)
            if current and current.current_step == 3:
                break
            await asyncio.sleep(0.01)

        await jobs.cancel_job(job.id)
        await asyncio.wait_for(task, timeout=3)
        elapsed = time.monotonic() - started
        final = await jobs.get_job(job.id)
        assert final is not None
        assert final.status == "cancelled"
        assert elapsed < 2.5

    asyncio.run(scenario())
