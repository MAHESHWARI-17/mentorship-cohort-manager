"""Tests for session lifecycle/emails, assignment email content, and nomination deletion."""
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from bson import ObjectId

from app.core.security import create_access_token, get_password_hash
from app.schemas.sessions import SessionStatus


@pytest.fixture(autouse=True)
async def clean_feature_collections(test_db):
    for name in (
        "batches",
        "sessions",
        "attendance",
        "batchAssignments",
        "batchAssignmentFiles",
        "mentorEvaluations",
        "microsoftNotifications",
        "talentnextProgress",
        "personIdentityClaims",
        "cohorts",
    ):
        await test_db[name].delete_many({})


async def _setup_mentor_batch_and_trainee(test_db, mentor_user, suffix="1"):
    cohort_res = await test_db.cohorts.insert_one({
        "name": f"Cohort {suffix}",
        "startDate": "2026-06-01",
        "endDate": "2026-12-31",
        "status": "active",
    })
    cohort_id = str(cohort_res.inserted_id)

    mentor_email = f"mentor.{suffix}@mphasis.com"
    await test_db.users.update_one(
        {"_id": ObjectId(mentor_user["id"])},
        {"$set": {"email": mentor_email}},
    )
    mentor_profile_res = await test_db.mentors.insert_one({
        "name": "Mentor User",
        "email": mentor_email,
        "employeeId": f"900000{suffix}"[:7],
        "userId": mentor_user["id"],
        "cohortId": cohort_id,
        "cohortIds": [cohort_id],
        "isActive": True,
    })
    mentor_profile_id = str(mentor_profile_res.inserted_id)

    trainee_res = await test_db.trainees.insert_one({
        "name": f"Trainee {suffix}",
        "email": f"trainee.{suffix}@mphasis.com",
        "employeeId": f"800000{suffix}"[:7],
        "cohortId": cohort_id,
        "mentorId": mentor_profile_id,
        "location": "Pune, India",
        "timezone": "Asia/Kolkata",
        "status": "active",
    })
    trainee_id = str(trainee_res.inserted_id)

    batch_res = await test_db.batches.insert_one({
        "mentorId": ObjectId(mentor_user["id"]),
        "cohortId": ObjectId(cohort_id),
        "name": f"Batch {suffix}",
        "status": "active",
        "traineeIds": [ObjectId(trainee_id)],
        "createdAt": datetime.now(timezone.utc),
    })
    return cohort_id, mentor_profile_id, trainee_id, str(batch_res.inserted_id)


@pytest.mark.asyncio
async def test_assignment_email_excludes_maximum_score(client, test_db, mentor_user, mentor_headers):
    _cid, _mid, _tid, batch_id = await _setup_mentor_batch_and_trainee(test_db, mentor_user, "1")
    due = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    create_res = await client.post(
        "/api/batch-assignments",
        json={"batchId": batch_id, "title": "Build API", "instructions": "Implement endpoints", "dueAt": due},
        headers=mentor_headers,
    )
    assert create_res.status_code == 201, create_res.text
    assignment_id = create_res.json()["id"]

    prep_res = await client.post(f"/api/integrations/prepare/assignment/{assignment_id}", headers=mentor_headers)
    assert prep_res.status_code == 200, prep_res.text
    drafts = prep_res.json()
    assert len(drafts) == 1
    body = parse_qs(urlparse(drafts[0]["url"]).query)["body"][0]
    assert "Build API" in body
    assert "Maximum score" not in body
    assert "maximum score" not in body.lower()


@pytest.mark.asyncio
async def test_session_cancel_delete_attendance_and_completed_email_rules(client, test_db, mentor_user, mentor_headers):
    _cid, _mid, trainee_id, batch_id = await _setup_mentor_batch_and_trainee(test_db, mentor_user, "2")
    assert "in_progress" not in [s.value for s in SessionStatus]

    # Reject in_progress in update schema
    create_res = await client.post(
        "/api/sessions/",
        json={
            "batchId": batch_id,
            "title": "Architecture Review",
            "description": "Review system design",
            "sessionDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "startTime": "10:00",
            "endTime": "11:00",
            "format": "online",
            "location": "",
        },
        headers=mentor_headers,
    )
    assert create_res.status_code == 200, create_res.text
    session_id = create_res.json()["id"]

    bad_status = await client.put(
        f"/api/sessions/{session_id}",
        json={"status": "in_progress"},
        headers=mentor_headers,
    )
    assert bad_status.status_code == 422

    # Cancel session -> prepare cancel email succeeds -> marking attendance is blocked -> delete cancelled works
    cancel_res = await client.post(f"/api/sessions/{session_id}/cancel", headers=mentor_headers)
    assert cancel_res.status_code == 200, cancel_res.text
    assert cancel_res.json()["status"] == "cancelled"

    cancel_mail = await client.post(f"/api/integrations/prepare/cancel/{session_id}", headers=mentor_headers)
    assert cancel_mail.status_code == 200, cancel_mail.text

    att_cancelled = await client.post(
        f"/api/sessions/{session_id}/attendance",
        json={"attendanceRecords": [{"traineeId": trainee_id, "status": "present"}]},
        headers=mentor_headers,
    )
    assert att_cancelled.status_code == 400
    assert "cancelled" in att_cancelled.json()["detail"].lower()

    del_cancelled = await client.delete(f"/api/sessions/{session_id}", headers=mentor_headers)
    assert del_cancelled.status_code == 200, del_cancelled.text

    # Create second session, mark attendance -> completed -> block emails, cancel, delete
    create_res_2 = await client.post(
        "/api/sessions/",
        json={
            "batchId": batch_id,
            "title": "Demo Session",
            "sessionDate": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "startTime": "14:00",
            "endTime": "15:00",
            "format": "in-person",
            "location": "Room 101",
        },
        headers=mentor_headers,
    )
    assert create_res_2.status_code == 200
    session_id_2 = create_res_2.json()["id"]

    att_ok = await client.post(
        f"/api/sessions/{session_id_2}/attendance",
        json={"attendanceRecords": [{"traineeId": trainee_id, "status": "present"}]},
        headers=mentor_headers,
    )
    assert att_ok.status_code == 200, att_ok.text

    completed_mail = await client.post(f"/api/integrations/prepare/calendar/{session_id_2}", headers=mentor_headers)
    assert completed_mail.status_code == 409
    assert "completed" in completed_mail.json()["detail"].lower()

    cancel_completed = await client.post(f"/api/sessions/{session_id_2}/cancel", headers=mentor_headers)
    assert cancel_completed.status_code == 400

    delete_completed = await client.delete(f"/api/sessions/{session_id_2}", headers=mentor_headers)
    assert delete_completed.status_code == 400


@pytest.mark.asyncio
async def test_legacy_in_progress_session_is_normalized_on_read(client, test_db, mentor_user, mentor_headers):
    _cid, _mid, _tid, batch_id = await _setup_mentor_batch_and_trainee(test_db, mentor_user, "3")
    s_res = await test_db.sessions.insert_one({
        "batchId": ObjectId(batch_id),
        "mentorId": ObjectId(mentor_user["id"]),
        "sessionDate": datetime.now(timezone.utc),
        "startTime": "09:00",
        "endTime": "10:00",
        "title": "Legacy Session",
        "status": "in_progress",
        "roster": [],
        "attendance": [],
        "createdAt": datetime.now(timezone.utc),
    })
    sid = str(s_res.inserted_id)

    list_res = await client.get(f"/api/sessions/?batch_id={batch_id}", headers=mentor_headers)
    assert list_res.status_code == 200
    assert list_res.json()[0]["status"] == "scheduled"

    get_res = await client.get(f"/api/sessions/{sid}", headers=mentor_headers)
    assert get_res.status_code == 200
    assert get_res.json()["status"] == "scheduled"


@pytest.mark.asyncio
async def test_nominator_and_admin_delete_nominated_trainees_and_mentors(
    client, test_db, admin_headers, nominator_headers, mentor_headers
):
    other_nom = await test_db.users.insert_one({
        "name": "Other Nominator",
        "email": "other.nom@mphasis.com",
        "employeeId": "7000099",
        "passwordHash": get_password_hash("Nom@123"),
        "role": "nominator",
        "isActive": True,
    })
    other_headers = {"Authorization": f"Bearer {create_access_token(subject=str(other_nom.inserted_id), role='nominator')}"}

    trainee_payload = {
        "name": "Asha Trainee",
        "email": "asha.trainee@mphasis.com",
        "employeeId": "4100001",
        "location": "Pune, India",
        "timezone": "Asia/Kolkata",
    }
    mentor_payload = {
        "name": "Vikram Mentor",
        "email": "vikram.mentor@mphasis.com",
        "employeeId": "4200001",
        "location": "Bengaluru, India",
        "timezone": "Asia/Kolkata",
    }

    t_res = await client.post("/api/nominations/trainees", json=trainee_payload, headers=nominator_headers)
    m_res = await client.post("/api/nominations/mentors", json=mentor_payload, headers=nominator_headers)
    assert t_res.status_code == 200, t_res.text
    assert m_res.status_code == 200, m_res.text
    tid = t_res.json()["id"]
    mid = m_res.json()["id"]

    # RBAC checks: unauthenticated, mentor, and other nominator rejected
    assert (await client.delete(f"/api/nominations/mine/trainees/{tid}")).status_code == 401
    assert (await client.delete(f"/api/nominations/mine/trainees/{tid}", headers=mentor_headers)).status_code == 403
    assert (await client.delete(f"/api/nominations/trainees/{tid}", headers=nominator_headers)).status_code == 403
    assert (await client.delete(f"/api/nominations/mine/trainees/{tid}", headers=other_headers)).status_code == 404
    assert (await client.delete(f"/api/nominations/mine/mentors/{mid}", headers=other_headers)).status_code == 404

    # Nominator deletes their own unallocated trainee and mentor; identity claims are freed
    del_t = await client.delete(f"/api/nominations/mine/trainees/{tid}", headers=nominator_headers)
    del_m = await client.delete(f"/api/nominations/mine/mentors/{mid}", headers=nominator_headers)
    assert del_t.status_code == 200 and del_m.status_code == 200
    assert await test_db.trainees.find_one({"_id": ObjectId(tid)}) is None
    assert await test_db.mentors.find_one({"_id": ObjectId(mid)}) is None

    # Re-nominate same email + employeeId succeeds because claims were released
    t_res2 = await client.post("/api/nominations/trainees", json=trainee_payload, headers=nominator_headers)
    m_res2 = await client.post("/api/nominations/mentors", json=mentor_payload, headers=nominator_headers)
    assert t_res2.status_code == 200, t_res2.text
    assert m_res2.status_code == 200, m_res2.text
    tid2 = t_res2.json()["id"]
    mid2 = m_res2.json()["id"]

    # Allocate both to an open cohort -> nominator is blocked from deleting; admin can delete cleanly
    cohort = await client.post(
        "/api/cohorts",
        json={"name": "Cohort Del", "startDate": "2026-06-01", "endDate": "2026-12-31"},
        headers=admin_headers,
    )
    assert cohort.status_code == 200
    cohort_id = cohort.json()["id"]
    assert (await client.post(f"/api/cohorts/{cohort_id}/trainees/allocate", json={"ids": [tid2]}, headers=admin_headers)).status_code == 200
    assert (await client.post(f"/api/cohorts/{cohort_id}/mentors/allocate", json={"ids": [mid2]}, headers=admin_headers)).status_code == 200
    assert (await client.put(f"/api/trainees/{tid2}/mentor", json={"mentorId": mid2}, headers=admin_headers)).status_code == 200

    assert (await client.delete(f"/api/nominations/mine/trainees/{tid2}", headers=nominator_headers)).status_code == 409
    assert (await client.delete(f"/api/nominations/mine/mentors/{mid2}", headers=nominator_headers)).status_code == 409

    # Admin deletes allocated trainee and mentor in open cohort
    admin_del_t = await client.delete(f"/api/nominations/trainees/{tid2}", headers=admin_headers)
    admin_del_m = await client.delete(f"/api/nominations/mentors/{mid2}", headers=admin_headers)
    assert admin_del_t.status_code == 200, admin_del_t.text
    assert admin_del_m.status_code == 200, admin_del_m.text
    assert await test_db.trainees.find_one({"_id": ObjectId(tid2)}) is None
    assert await test_db.mentors.find_one({"_id": ObjectId(mid2)}) is None


@pytest.mark.asyncio
async def test_admin_delete_blocked_for_closed_cohort_or_mentor_with_batches(
    client, test_db, admin_headers, mentor_user
):
    cohort_id, mentor_profile_id, trainee_id, _batch_id = await _setup_mentor_batch_and_trainee(test_db, mentor_user, "4")

    # Mentor has an existing batch -> admin cannot delete mentor
    mentor_block = await client.delete(f"/api/nominations/mentors/{mentor_profile_id}", headers=admin_headers)
    assert mentor_block.status_code == 409

    # Closed cohort -> admin cannot delete trainee
    await test_db.cohorts.update_one({"_id": ObjectId(cohort_id)}, {"$set": {"status": "closed"}})
    trainee_block = await client.delete(f"/api/nominations/trainees/{trainee_id}", headers=admin_headers)
    assert trainee_block.status_code == 409
