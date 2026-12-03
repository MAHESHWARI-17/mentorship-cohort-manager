from datetime import datetime, timezone

from bson import ObjectId

from app.core.security import verify_password


async def test_credential_export_activates_only_selected_pending_cohort_mentors(
    client, admin_headers, mentor_headers, mentor_user, test_db, caplog
):
    cohort = ObjectId()
    other_cohort = ObjectId()
    await test_db.cohorts.insert_many([{"_id": cohort}, {"_id": other_cohort}])

    async def add_mentor(name, cohort_id, **fields):
        result = await test_db.mentors.insert_one({
            "name": name,
            "email": f"{name}@mphasis.com",
            "cohortIds": [str(cohort_id)],
            "employeeId": "1234567",
            "createdAt": datetime.now(timezone.utc),
            **fields,
        })
        return str(result.inserted_id)

    new_id = await add_mentor("new", cohort)
    individual_id = await add_mentor("individual", cohort)
    other_id = await add_mentor("other", other_cohort)
    completed_id = await add_mentor(
        "completed", cohort, userId=mentor_user["id"], firstLoginPasswordReset=True
    )
    path = f"/api/cohorts/{cohort}/mentors/export-credentials"
    selection = {"ids": [new_id, new_id, other_id, completed_id]}

    assert (await client.post(path, json=selection, headers=mentor_headers)).status_code == 403

    response = await client.post(path, json=selection, headers=admin_headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    row, = response.json()["mentors"]
    assert row["email"] == "new@mphasis.com"
    password = row["temporaryPassword"]
    assert password[0].isalpha()
    assert password not in caplog.text

    mentor = await test_db.mentors.find_one({"_id": ObjectId(new_id)})
    user = await test_db.users.find_one({"_id": ObjectId(mentor["userId"])})
    assert user["firstLoginPasswordReset"] is True
    assert user["temporaryPassword"] is None
    assert verify_password(password, user["passwordHash"])
    assert not await test_db.users.find_one({"email": "other@mphasis.com"})

    listing = await client.get(f"/api/cohorts/{cohort}/mentors", headers=admin_headers)
    mentors = {item["id"]: item for item in listing.json()["items"]}
    assert mentors[new_id]["firstLoginPasswordResetUser"] is True
    assert mentors[new_id]["firstLoginPasswordReset"] is False
    assert mentors[completed_id]["firstLoginPasswordResetUser"] is False
    assert mentors[completed_id]["firstLoginPasswordReset"] is True
    assert password not in listing.text

    second = await client.post(path, json={"ids": [new_id]}, headers=admin_headers)
    new_password = second.json()["mentors"][0]["temporaryPassword"]
    assert new_password != password
    user = await test_db.users.find_one({"_id": user["_id"]})
    assert verify_password(new_password, user["passwordHash"])
    assert not verify_password(password, user["passwordHash"])

    reset = await client.post("/api/auth/reset-temporary-password", json={
        "email": row["email"],
        "tempPassword": new_password,
        "newPassword": "NewMentorPass1!",
        "confirmPassword": "NewMentorPass1!",
    })
    assert reset.status_code == 200
    completed_export = await client.post(path, json={"ids": [new_id]}, headers=admin_headers)
    assert completed_export.json()["mentors"] == []

    activation = await client.post(f"/api/mentors/{individual_id}/activate-login", headers=admin_headers)
    assert activation.status_code == 200
    assert activation.json()["temporaryPassword"]


async def test_feedback_dropdown_normalizes_saved_and_legacy_options(
    client, admin_headers, mentor_headers, mentor_user, test_db
):
    response = await client.post("/api/feedback-templates", headers=admin_headers, json={
        "name": "Dropdown form",
        "fields": [{"key": "grade", "label": "Grade", "type": "select", "options": "A, B, , C, A"}],
    })
    assert response.status_code == 200
    template = response.json()
    assert template["fields"][0]["options"] == ["A", "B", "C"]

    saved = await test_db.feedbackTemplates.find_one({"_id": ObjectId(template["id"])})
    assert saved["fields"][0]["options"] == ["A", "B", "C"]
    saved["fields"][0]["options"] = ["A, B, C"]
    await test_db.feedbackTemplates.update_one({"_id": saved["_id"]}, {"$set": {"fields": saved["fields"]}})

    preview = await client.get(f"/api/feedback-templates/{template['id']}", headers=admin_headers)
    assert preview.status_code == 200
    assert preview.json()["fields"][0]["options"] == ["A", "B", "C"]

    cohort_id = ObjectId()
    form = await test_db.cohortFeedbackForms.insert_one({"fields": saved["fields"]})
    await test_db.cohorts.insert_one({"_id": cohort_id, "feedbackFormId": str(form.inserted_id)})
    await test_db.mentors.insert_one({"cohortIds": [str(cohort_id)], "userId": mentor_user["id"]})
    live_form = await client.get(f"/api/cohorts/{cohort_id}/feedback-form", headers=mentor_headers)
    assert live_form.status_code == 200
    assert live_form.json()["fields"][0]["options"] == ["A", "B", "C"]
