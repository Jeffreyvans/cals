from django.urls import path

from . import views as v

app_name = "studentportal"

urlpatterns = [
    path("tasks/", v.action_tasks, name="tasks"),
    path("tasks/manage/", v.task_manage, name="task_manage"),
    path("notices/", v.student_notices, name="notices"),
    path("notices/quick-links/", v.quick_link_manage, name="quick_links"),
    path("programmes/", v.student_programmes, name="programmes"),

    path("payments/gateways/", v.gateway_manage, name="gateways"),
    path("payments/options/<int:pk>/", v.payment_options, name="payment_options"),
    path("payments/proof/new/", v.proof_upload, name="proof_upload"),
    path("payments/proof/mine/", v.proof_uploads, name="proof_uploads"),
    path("payments/proof/queue/", v.proof_queue, name="proof_queue"),
    path("payments/proof/<uuid:token>/", v.proof_decide, name="proof_decide"),
    path("payments/missing/", v.missing_payment, name="missing_payment"),
    path("payments/missing/queue/", v.missing_payment_queue, name="missing_queue"),
    path("payments/missing/<uuid:token>/", v.missing_payment_resolve, name="missing_resolve"),

    path("evaluations/manage/", v.evaluation_manage, name="evaluation_manage"),
    path("evaluations/manage/<uuid:token>/", v.evaluation_detail, name="evaluation_detail"),
    path("evaluations/", v.evaluations, name="evaluations"),
    path("evaluations/<uuid:token>/", v.evaluation_fill, name="evaluation_fill"),
    path("evaluations/<uuid:token>/results/", v.evaluation_results, name="evaluation_results"),

    path("documents/requests/", v.document_requests, name="document_requests"),
    path("documents/requests/<uuid:token>/", v.document_request_detail, name="document_request_detail"),
    path("documents/requests/<uuid:token>/pdf/", v.document_request_pdf, name="document_pdf"),
    path("documents/review/", v.document_request_review, name="document_review"),
    path("documents/review/<uuid:token>/", v.document_request_decide, name="document_decide"),

    path("residence/", v.residence, name="residence"),
    path("residence/manage/", v.residence_manage, name="residence_manage"),
    path("residence/requests/<uuid:token>/", v.residence_request_decide, name="residence_request_decide"),

    path("learning/", v.learning_hub, name="learning_hub"),
    path("wellbeing/", v.wellbeing_support, name="wellbeing_support"),
    path("wellbeing/slots/", v.counselling_slot_manage, name="counselling_slots"),
    path("wellbeing/contacts/", v.emergency_contact_manage, name="emergency_contacts"),

    path("details/", v.detail_changes, name="detail_changes"),
    path("details/review/", v.detail_change_review, name="detail_review"),
    path("consent/", v.consent_centre, name="consent"),
    path("consent/export/", v.consent_export, name="consent_export"),
    path("consent/who-can-see/", v.who_can_see, name="who_can_see"),

    path("services/", v.student_services, name="services"),
    path("services/review/", v.service_review, name="service_review"),
    path("services/meals/", v.meal_eligibility_manage, name="meal_manage"),
    path("email/", v.institutional_email, name="institutional_email"),
    path("security/sign-out-everywhere/", v.sign_out_everywhere, name="sign_out_everywhere"),
]
