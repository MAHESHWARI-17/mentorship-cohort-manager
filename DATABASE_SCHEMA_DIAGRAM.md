# Cohort Manager — Current Schema Diagram

Current application data model only. The diagram describes collection relationships and does not include example or seed records.

```mermaid
erDiagram
    USERS {
        ObjectId _id PK
        string name
        string email UK
        string passwordHash
        string role
        boolean isActive
        boolean firstLoginPasswordReset
        string employeeId "optional for admins"
        date createdAt
        date updatedAt
        date lastLoginAt
    }

    PERSON_IDENTITY_CLAIMS {
        ObjectId _id PK
        string claim UK "normalized email or employeeId"
        string ownerType
        string ownerId
    }

    COHORTS {
        ObjectId _id PK
        string name
        string status
        string startDate
        string endDate
        string_array nominatorIds
        string trainingPlanId
        string feedbackFormId
        array talentnextCourses
    }

    MENTORS {
        ObjectId _id PK
        ObjectId_string cohortId FK "legacy primary reference"
        string_array cohortIds FK "all memberships"
        object cohortAccess "cohortId to enabled"
        array cohortAssignmentHistory
        array cohortAccessHistory
        boolean isActive "global account status"
        string userId FK
        string nominatedBy FK
        string name
        string email
        string employeeId "globally unique person claim"
        string department
        string location
        string timezone
        string status
    }

    TRAINEES {
        ObjectId _id PK
        ObjectId_string cohortId FK
        array cohortAssignmentHistory
        ObjectId_string mentorId FK
        string nominatedBy FK
        string name
        string email
        string employeeId "globally unique person claim"
        string department
        string location
        string timezone
        string status
        date droppedOutAt
        string dropoutReason
    }

    TRAINING_TEMPLATES {
        ObjectId _id PK
        string name
        int totalWeeks
        array weeks
        array talentnextCourses "courseId, isMandatory"
    }

    COHORT_TRAINING_PLANS {
        ObjectId _id PK
        ObjectId_string cohortId FK
        string name
        int totalWeeks
        int coreWeeks
        int bufferWeeks
        array weeks
        array talentnextCourses "courseId, isMandatory"
    }

    FEEDBACK_TEMPLATES {
        ObjectId _id PK
        string name
        array fields
        date createdAt
    }

    COHORT_FEEDBACK_FORMS {
        ObjectId _id PK
        ObjectId_string cohortId FK
        string name
        array fields
        date createdAt
    }

    PROGRESS {
        ObjectId _id PK
        ObjectId_string cohortId FK
        ObjectId_string traineeId FK
        ObjectId_string mentorId FK
        ObjectId_string planId FK
        array items
        number percentComplete
    }

    FEEDBACK_RESPONSES {
        ObjectId _id PK
        ObjectId_string cohortId FK
        ObjectId_string traineeId FK
        ObjectId_string mentorId FK
        ObjectId_string formId FK
        int weekNumber
        object answers
    }

    MENTOR_EVALUATIONS {
        ObjectId _id PK
        string traineeId FK
        string cohortId FK
        string mentorId FK
        object competencyScores "5 ratings, 1-5"
        object behaviorScores "6 ratings, 1-5"
        object attendance "counts and rate"
        object scoreSummary "total out of 100"
        string strengths
        string growthAreas
        string recommendation
        boolean mentorshipSkill "requires ready_now"
        date submittedAt
        date updatedAt
    }

    TALENTNEXT_COURSES {
        ObjectId _id PK
        string name
    }

    TALENTNEXT_PROGRESS {
        ObjectId _id PK
        ObjectId_string cohortId FK
        ObjectId_string traineeId FK
        object completionMap
    }

    BATCHES {
        ObjectId _id PK
        ObjectId mentorId FK
        ObjectId cohortId FK
        string name
        string status
        ObjectId_array traineeIds
        string timezone
    }

    BATCH_ASSIGNMENTS {
        ObjectId _id PK
        string batchId FK
        string cohortId FK
        string mentorId FK
        string title
        string instructions
        date dueAt
        number maxScore "10"
        object grades "traineeId to score out of 10"
        object files "traineeId to file metadata"
    }

    BATCH_ASSIGNMENT_FILES {
        ObjectId _id PK
        string assignmentId FK
        string traineeId FK
        string filename
        string contentType
        number size
        binary fileData
        date uploadedAt
    }

    SESSIONS {
        ObjectId _id PK
        ObjectId batchId FK
        ObjectId mentorId FK
        date sessionDate
        string startTime
        string endTime
        string title
        string status
        array roster
        array attendance "embedded: traineeId, status, markedAt, markedBy"
    }

    USERS ||--o| MENTORS : "mentor login profile"
    PERSON_IDENTITY_CLAIMS }o--|| USERS : "nominator/user identity claim"
    PERSON_IDENTITY_CLAIMS }o--|| MENTORS : "mentor identity claim"
    PERSON_IDENTITY_CLAIMS }o--|| TRAINEES : "trainee identity claim"
    USERS }o--o{ COHORTS : "nominatorIds access"
    COHORTS }o--o{ MENTORS : "many-to-many cohortIds"
    COHORTS ||--o{ TRAINEES : includes
    MENTORS ||--o{ TRAINEES : "assigned mentor"
    COHORTS ||--o{ COHORT_TRAINING_PLANS : configures
    COHORTS ||--o{ COHORT_FEEDBACK_FORMS : configures
    COHORTS ||--o{ BATCHES : contains
    MENTORS ||--o{ BATCHES : creates
    BATCHES }o--o{ TRAINEES : "traineeIds membership"
    BATCHES ||--o{ SESSIONS : schedules
    BATCHES ||--o{ BATCH_ASSIGNMENTS : assigns
    MENTORS ||--o{ BATCH_ASSIGNMENTS : creates
    BATCH_ASSIGNMENTS ||--o{ BATCH_ASSIGNMENT_FILES : attaches
    MENTORS ||--o{ SESSIONS : leads
    TRAINEES ||--o{ PROGRESS : tracks
    TRAINEES ||--o{ FEEDBACK_RESPONSES : receives
    TRAINEES ||--o{ MENTOR_EVALUATIONS : evaluated
    MENTORS ||--o{ MENTOR_EVALUATIONS : submits
    COHORTS ||--o{ MENTOR_EVALUATIONS : scopes
    TRAINEES ||--o{ TALENTNEXT_PROGRESS : tracks
    COHORTS ||--o{ TALENTNEXT_PROGRESS : scopes
    TALENTNEXT_COURSES }o--o{ TRAINING_TEMPLATES : "template course assignments"
    TALENTNEXT_COURSES }o--o{ COHORT_TRAINING_PLANS : "copied plan assignments"
    TALENTNEXT_COURSES }o--o{ COHORTS : "cohort course assignments"
```

## Notes

- Attendance is an embedded array in each session, not a separate collection in the current flow. This keeps attendance attached to the meeting where it was recorded.
- The session roster is also stored as a snapshot, so changes to a batch later do not rewrite that session's roster.
- Training plans and feedback forms are copied into cohort-specific collections when configured.
- TalentNext course selections are stored on reusable training templates and copied to cohort training plans when applied.
- IDs are not fully uniform across older API paths: some references use strings while others use BSON `ObjectId` values.
- A trainee is limited to one active batch at a time by application logic.
- Each trainee has at most one leadership evaluation per cohort. Its score combines competencies (60 points), behaviors (30 points), and attendance (10 points); the calculation and attendance rules are documented in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).
- Nominator, mentor, and trainee identities use globally unique seven-digit employee IDs and `@mphasis.com` email addresses.
