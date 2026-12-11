# CA Phase 6: Documents, Workflows & Notifications Report

- **Models:** `CAClientGroup`, `CAWorkItem`, `CAClientDocumentRequest`, `CAReminderPreference` in [workflow_models.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/workflow_models.py).
- **Services:** `CAWorkflowService` & `CANotificationService` ([workflow_services.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/workflow_services.py)) using `apps.notifications.models.Notification` with `event_key` deduplication.
- **Owner/Accountant Document Upload:** `/api/v1/ca/owner/document-requests/<id>/upload/` & `/settings/tax-approvals` let company owners/accountants upload requested evidence without gaining access to restricted tax workspaces.
