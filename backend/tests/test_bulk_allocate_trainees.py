"""Tests for bulk trainee cohort allocation, idempotency, race safety, and audit."""
import pytest
from bson import ObjectId


async def _create_cohort(client, admin_headers, name="Cohort Alpha", status="draft"):
    res = await client.post(
        "/api/cohorts",
        json={"name": name, "startDate": "2026-06-01", "endDate": "2026-06-30"},
        headers=admin_headers,
    )
    assert res.status_code == 200
    cid = res.json()["id"]
    if status == "active":
        tpl = await client.post(
            "/api/training-templates",
            json={"name": f"TPL-{name}", "totalWeeks": 1, "weeks": [{"weekNumber": 1, "title": "W1", "courses": [{"title": "C1", "description": "", "durationHrs": 1.0}]}]},
            headers=admin_headers,
        )
        fb = await client.post(
            "/api/feedback-templates",
            json={"name": f"FB-{name}", "fields": [{"key": "notes", "label": "Notes", "type": "text", "options": [], "required": False}]},
            headers=admin_headers,
        )
        conf = await client.put(
            f"/api/cohorts/{cid}/configure",
            json={"trainingTemplateId": tpl.json()["id"], "feedbackTemplateId": fb.json()["id"]},
            headers=admin_headers,
        )
        assert conf.status_code == 200
        p = await client.patch(f"/api/cohorts/{cid}/status", json={"status": "active"}, headers=admin_headers)
        assert p.status_code == 200
    elif status != "draft":
        p = await client.patch(f"/api/cohorts/{cid}/status", json={"status": status}, headers=admin_headers)
        assert p.status_code == 200
    return cid


async def _create_trainee(client, headers, idx):
    res = await client.post(
        "/api/nominations/trainees",
        json={
            "name": f"Trainee {idx}",
            "email": f"trainee.{idx}@mphasis.com",
            "employeeId": f"{3000000 + idx}",
            "location": "Pune, India",
            "timezone": "Asia/Kolkata",
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


@pytest.mark.asyncio
async def test_bulk_allocate_trainees_single_multiple_and_dedup(client, db, admin_headers, admin_user):
    cohort_id = await _create_cohort(client, admin_headers, "Cohort Active", status="active")
    t1 = await _create_trainee(client, admin_headers, 1)
    t2 = await _create_trainee(client, admin_headers, 2)
    t3 = await _create_trainee(client, admin_headers, 3)

    # Single trainee
    res1 = await client.post(
        f"/api/cohorts/{cohort_id}/trainees/allocate",
        json={"ids": [t1]},
        headers=admin_headers,
    )
    assert res1.status_code == 200
    b1 = res1.json()
    assert b1["allocated"] == 1
    assert b1["cohortId"] == cohort_id
    assert b1["cohortName"] == "Cohort Active"
    assert len(b1["assigned"]) == 1
    assert b1["summary"] == {"requested": 1, "assigned": 1, "skipped": 0, "failed": 0}
    assert b1["batchId"]

    # Multiple trainees with duplicate id in payload
    res2 = await client.post(
        f"/api/cohorts/{cohort_id}/trainees/allocate",
        json={"ids": [t2, t3, t2]},
        headers=admin_headers,
    )
    assert res2.status_code == 200
    b2 = res2.json()
    assert b2["allocated"] == 2
    assert b2["summary"] == {"requested": 2, "assigned": 2, "skipped": 0, "failed": 0}

    # Verify audit collection & history entry
    audit = await db.cohortBulkAssignments.find_one({"_id": ObjectId(b2["batchId"])})
    assert audit is not None
    assert audit["performedBy"] == admin_user["id"]
    assert audit["cohortId"] == cohort_id
    assert audit["summary"] == {"requested": 2, "assigned": 2, "skipped": 0, "failed": 0}

    t2_doc = await db.trainees.find_one({"_id": ObjectId(t2)})
    assert len(t2_doc["cohortAssignmentHistory"]) == 1
    hist = t2_doc["cohortAssignmentHistory"][0]
    assert hist["assignedBy"] == admin_user["id"]
    assert hist["bulkAssignmentId"] == b2["batchId"]


@pytest.mark.asyncio
async def test_bulk_allocate_validation_limits_closed_and_unknown_cohort(client, admin_headers):
    cohort_id = await _create_cohort(client, admin_headers, "Draft Cohort", status="draft")
    closed_id = await _create_cohort(client, admin_headers, "Closed Cohort", status="closed")

    # Empty ids -> 400
    assert (await client.post(f"/api/cohorts/{cohort_id}/trainees/allocate", json={"ids": []}, headers=admin_headers)).status_code == 400

    # > 200 unique ids -> 422 TOO_MANY_IDS
    too_many = [str(ObjectId()) for _ in range(201)]
    res_many = await client.post(f"/api/cohorts/{cohort_id}/trainees/allocate", json={"ids": too_many}, headers=admin_headers)
    assert res_many.status_code == 422
    assert res_many.json()["code"] == "TOO_MANY_IDS"

    # Closed cohort -> 409
    t1 = await _create_trainee(client, admin_headers, 10)
    res_closed = await client.post(f"/api/cohorts/{closed_id}/trainees/allocate", json={"ids": [t1]}, headers=admin_headers)
    assert res_closed.status_code == 409

    # Unknown cohort -> 404
    res_unknown = await client.post(f"/api/cohorts/{ObjectId()}/trainees/allocate", json={"ids": [t1]}, headers=admin_headers)
    assert res_unknown.status_code == 404


@pytest.mark.asyncio
async def test_bulk_allocate_partial_skip_other_cohort_and_idempotency(client, db, admin_headers):
    cohort_a = await _create_cohort(client, admin_headers, "Cohort A", status="active")
    cohort_b = await _create_cohort(client, admin_headers, "Cohort B", status="draft")

    t_same = await _create_trainee(client, admin_headers, 20)
    t_other = await _create_trainee(client, admin_headers, 21)
    t_pool = await _create_trainee(client, admin_headers, 22)

    # Put t_same in cohort_a, t_other in cohort_b
    await client.post(f"/api/cohorts/{cohort_a}/trainees/allocate", json={"ids": [t_same]}, headers=admin_headers)
    await client.post(f"/api/cohorts/{cohort_b}/trainees/allocate", json={"ids": [t_other]}, headers=admin_headers)

    unknown_oid = str(ObjectId())
    res = await client.post(
        f"/api/cohorts/{cohort_a}/trainees/allocate",
        json={"ids": [t_same, t_other, t_pool, "not-an-oid", unknown_oid]},
        headers=admin_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["allocated"] == 1
    assert body["summary"] == {"requested": 5, "assigned": 1, "skipped": 2, "failed": 2}

    skipped_by_id = {s["id"]: s for s in body["skipped"]}
    assert skipped_by_id[t_same]["code"] == "ALREADY_IN_THIS_COHORT"
    assert skipped_by_id[t_other]["code"] == "ASSIGNED_TO_OTHER_COHORT"
    assert skipped_by_id[t_other]["currentCohortId"] == cohort_b
    assert skipped_by_id[t_other]["currentCohortName"] == "Cohort B"

    # t_other was NOT moved and got no extra history entry
    t_other_doc = await db.trainees.find_one({"_id": ObjectId(t_other)})
    assert t_other_doc["cohortId"] == cohort_b
    assert len(t_other_doc["cohortAssignmentHistory"]) == 1

    failed_by_id = {f["id"]: f for f in body["failed"]}
    assert failed_by_id["not-an-oid"]["code"] == "INVALID_ID"
    assert failed_by_id[unknown_oid]["code"] == "NOT_FOUND"

    # Idempotency: re-running [t_pool] assigns 0, skips ALREADY_IN_THIS_COHORT, no extra history
    again = await client.post(
        f"/api/cohorts/{cohort_a}/trainees/allocate",
        json={"ids": [t_pool]},
        headers=admin_headers,
    )
    assert again.status_code == 200
    assert again.json()["allocated"] == 0
    assert again.json()["skipped"][0]["code"] == "ALREADY_IN_THIS_COHORT"
    t_pool_doc = await db.trainees.find_one({"_id": ObjectId(t_pool)})
    assert len(t_pool_doc["cohortAssignmentHistory"]) == 1


@pytest.mark.asyncio
async def test_bulk_allocate_simulated_db_error_and_race(client, db, admin_headers, monkeypatch):
    cohort_a = await _create_cohort(client, admin_headers, "Cohort Race", status="active")
    cohort_b = await _create_cohort(client, admin_headers, "Cohort Winner", status="active")
    t_ok = await _create_trainee(client, admin_headers, 30)
    t_err = await _create_trainee(client, admin_headers, 31)
    t_race = await _create_trainee(client, admin_headers, 32)

    coll_cls = type(db.trainees)
    orig_update_one = coll_cls.update_one

    async def patched_update_one(self, filter_doc, update_doc, *args, **kwargs):
        if self.name == "trainees":
            oid_str = str(filter_doc.get("_id"))
            if oid_str == t_err:
                raise RuntimeError("Simulated write error")
            if oid_str == t_race and filter_doc.get("cohortId") is None:
                # Simulate another request winning the race before update_one executes
                await orig_update_one(
                    self,
                    {"_id": ObjectId(t_race)},
                    {"$set": {"cohortId": cohort_b}},
                )
        return await orig_update_one(self, filter_doc, update_doc, *args, **kwargs)

    monkeypatch.setattr(coll_cls, "update_one", patched_update_one)

    res = await client.post(
        f"/api/cohorts/{cohort_a}/trainees/allocate",
        json={"ids": [t_ok, t_err, t_race]},
        headers=admin_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["allocated"] == 1
    assert body["assigned"][0]["id"] == t_ok
    assert body["failed"][0]["id"] == t_err
    assert body["failed"][0]["code"] == "UPDATE_FAILED"
    assert body["skipped"][0]["id"] == t_race
    assert body["skipped"][0]["code"] == "ASSIGNED_TO_OTHER_COHORT"
    assert body["skipped"][0]["currentCohortId"] == cohort_b


@pytest.mark.asyncio
async def test_bulk_allocate_rbac_and_individual_regression(client, db, admin_headers, nominator_headers, mentor_headers):
    cohort_a = await _create_cohort(client, admin_headers, "Cohort One", status="active")
    cohort_b = await _create_cohort(client, admin_headers, "Cohort Two", status="active")
    t1 = await _create_trainee(client, admin_headers, 40)

    assert (await client.post(f"/api/cohorts/{cohort_a}/trainees/allocate", json={"ids": [t1]}, headers=nominator_headers)).status_code == 403
    assert (await client.post(f"/api/cohorts/{cohort_a}/trainees/allocate", json={"ids": [t1]}, headers=mentor_headers)).status_code == 403

    # Individual assign, change, remove unchanged
    r1 = await client.put(f"/api/nominations/trainees/{t1}/cohort", json={"cohortId": cohort_a}, headers=admin_headers)
    assert r1.status_code == 200 and r1.json()["cohortId"] == cohort_a
    r2 = await client.put(f"/api/nominations/trainees/{t1}/cohort", json={"cohortId": cohort_b}, headers=admin_headers)
    assert r2.status_code == 200 and r2.json()["cohortId"] == cohort_b
    r3 = await client.put(f"/api/nominations/trainees/{t1}/cohort", json={"cohortId": None}, headers=admin_headers)
    assert r3.status_code == 200 and r3.json()["cohortId"] is None

    # Mentor allocation unchanged
    m_res = await client.post(
        "/api/nominations/mentors",
        json={"name": "Mentor Reg", "email": "mentor.reg@mphasis.com", "employeeId": "7776665"},
        headers=admin_headers,
    )
    assert m_res.status_code == 200
    m_id = m_res.json()["id"]
    m_alloc = await client.post(f"/api/cohorts/{cohort_a}/mentors/allocate", json={"ids": [m_id]}, headers=admin_headers)
    assert m_alloc.status_code == 200 and m_alloc.json()["allocated"] == 1
