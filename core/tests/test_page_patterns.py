from django.template import Context, Template
from django.test import SimpleTestCase, TestCase


class PagePatternComponentTests(SimpleTestCase):
    def render(self, text, **ctx):
        return Template(text).render(Context(ctx))

    def test_page_header_renders_title_subtitle_meta_and_actions(self):
        html = self.render(
            "{% include 'components/page_header.html' with title='Students' subtitle='Manage records' kicker='Academics' icon='book' meta='<span>42 total</span>' actions='<a class=\"btn\" href=\"/add/\">Add</a>' %}"
        )
        self.assertIn('class="page-header"', html)
        self.assertIn('class="page-kicker"', html)
        self.assertIn('Academics', html)
        self.assertIn('<h1 class="page-title">Students</h1>', html)
        self.assertIn('class="page-subtitle"', html)
        self.assertIn('Manage records', html)
        self.assertIn('class="page-meta"', html)
        self.assertIn('42 total', html)
        self.assertIn('class="page-actions"', html)
        self.assertIn('href="/add/"', html)

    def test_filter_bar_renders_get_form_actions_and_reset(self):
        html = self.render(
            "{% include 'components/filter_bar.html' with action='/students/' aria_label='Student filters' fields='<label>Search<input name=\"q\"></label>' reset_url='/students/' export_url='/students/export/' %}"
        )
        self.assertIn('<form class="filter-bar"', html)
        self.assertIn('method="get"', html)
        self.assertIn('action="/students/"', html)
        self.assertIn('aria-label="Student filters"', html)
        self.assertIn('name="q"', html)
        self.assertIn('type="submit"', html)
        self.assertIn('href="/students/"', html)
        self.assertIn('href="/students/export/"', html)

    def test_data_table_contract_has_toolbar_table_empty_and_pagination(self):
        html = self.render(
            "{% include 'components/data_table.html' with title='Payments' searchable=True column_toggle=True filter_label='Status' filter_options=options headers=headers rows=rows export_url='/export/' %}",
            options=["Paid", "Pending"],
            headers=["Name", "Amount"],
            rows=[["Ada", "100"]],
        )
        self.assertIn('data-data-table', html)
        self.assertIn('data-table-search', html)
        self.assertIn('placeholder="Search..."', html)
        self.assertIn('data-table-filter', html)
        self.assertIn('option value="Paid"', html)
        self.assertIn('data-column-toggle="0"', html)
        self.assertIn('data-table-pagination', html)
        self.assertIn('class="data-table-empty"', html)
        self.assertIn('No rows match your search.', html)
        self.assertIn('href="/export/"', html)
        self.assertNotIn('�', html)

    def test_empty_state_renders_icon_message_and_action(self):
        html = self.render(
            "{% include 'components/empty_state.html' with icon='book' title='No students yet' message='Add the first student.' action_url='/students/add/' action_label='Add student' %}"
        )
        self.assertIn('class="empty-state"', html)
        self.assertIn('No students yet', html)
        self.assertIn('Add the first student.', html)
        self.assertIn('href="/students/add/"', html)
        self.assertIn('Add student', html)

    def test_detail_list_renders_label_value_pairs(self):
        html = self.render(
            "{% include 'components/detail_list.html' with items=items %}",
            items=[
                {"label": "Student no", "value": "STU-001"},
                {"label": "Programme", "value": "BSc", "url": "/p/1/"},
                {"label": "Notes", "value": "None", "full": True},
            ],
        )
        self.assertIn('class="detail-list"', html)
        self.assertIn('<dt>Student no</dt>', html)
        self.assertIn('<dd>STU-001</dd>', html)
        self.assertIn('href="/p/1/"', html)
        self.assertIn('detail-item-full', html)

    def test_form_fieldset_renders_legend_and_fields(self):
        html = self.render(
            "{% include 'components/form_fieldset.html' with legend='Profile' help='Basic details' fields=fields %}",
            fields=[
                {"name": "first_name", "label": "First name", "type": "text", "required": True},
                {"name": "bio", "label": "Bio", "type": "textarea", "rows": 3},
                {"name": "role", "label": "Role", "type": "select", "options": [{"value": "admin", "label": "Admin"}]},
            ],
        )
        self.assertIn('<fieldset class="fieldset">', html)
        self.assertIn('<legend>Profile</legend>', html)
        self.assertIn('Basic details', html)
        self.assertIn('name="first_name"', html)
        self.assertIn('required', html)
        self.assertIn('<textarea', html)
        self.assertIn('name="bio"', html)
        self.assertIn('<select id="role" name="role"', html)
        self.assertIn('Admin', html)

    def test_confirm_panel_renders_post_form_and_cancel(self):
        html = self.render(
            "{% include 'components/confirm_panel.html' with title='Delete invoice' text='This cannot be undone.' action_url='/invoice/1/delete/' cancel_url='/invoice/1/' confirm_label='Delete invoice' hidden=hidden %}",
            hidden={"next": "/invoices/"},
        )
        self.assertIn('class="confirm-panel"', html)
        self.assertIn('Delete invoice', html)
        self.assertIn('This cannot be undone.', html)
        self.assertIn('method="post"', html)
        self.assertIn('action="/invoice/1/delete/"', html)
        self.assertIn('<form', html)
        self.assertIn('name="next"', html)
        self.assertIn('href="/invoice/1/"', html)

    def test_confirm_dialog_renders_modal_post_form(self):
        html = self.render(
            "{% include 'components/confirm_dialog.html' with id='deleteDialog' title='Delete record' action_url='/x/delete/' confirm_label='Delete' %}"
        )
        self.assertIn('<dialog class="modal"', html)
        self.assertIn('id="deleteDialog"', html)
        self.assertIn('aria-labelledby="deleteDialog-title"', html)
        self.assertIn('method="post"', html)
        self.assertIn('action="/x/delete/"', html)
        self.assertIn('data-modal-close', html)

    def test_loading_skeleton_has_status_and_variants(self):
        base = self.render("{% include 'components/loading_skeleton.html' with label='Loading students' %}")
        table = self.render("{% include 'components/loading_skeleton.html' with variant='table' label='Loading table' %}")
        detail = self.render("{% include 'components/loading_skeleton.html' with variant='detail' label='Loading detail' %}")
        self.assertIn('role="status"', base)
        self.assertIn('aria-label="Loading students"', base)
        self.assertIn('class="skeleton skeleton-line"', base)
        self.assertIn('skeleton-block', table)
        self.assertIn('Loading detail', detail)

    def test_report_summary_renders_items(self):
        html = self.render(
            "{% include 'components/report_summary.html' with items=items %}",
            items=[{"label": "Total", "value": "KES 10,000", "meta": "This term"}],
        )
        self.assertIn('class="report-summary"', html)
        self.assertIn('report-summary-label', html)
        self.assertIn('Total', html)
        self.assertIn('KES 10,000', html)
        self.assertIn('This term', html)


class ErrorPatternTests(TestCase):
    def test_error_page_template_has_no_mojibake_title(self):
        from pathlib import Path
        text = Path('templates/errors/page.html').read_text(encoding='utf-8')
        self.assertIn('{{ error_title }} - {% brand_name %}', text)
        self.assertNotIn('�', text)

    def test_inline_error_template_renders_message_steps(self):
        html = Template("{% include 'errors/inline.html' %}").render(Context({
            'message': 'Something failed',
            'request': type('R', (), {'path': '/test/'})(),
            'support': {'phone': '000', 'email': 'help@example.com'},
        }))
        # fallback path renders message tag block when not an error_spec
        self.assertIn('Something failed', html)


class PagePatternCssContractTests(SimpleTestCase):
    def test_components_css_defines_stage3_pattern_selectors(self):
        from pathlib import Path
        css = Path('static/css/components.css').read_text(encoding='utf-8')
        for selector in [
            '.page-header',
            '.filter-bar',
            '.detail-list',
            '.confirm-panel',
            '.loading-skeleton',
            '.report-summary',
            '.report-layout',
            '.form-actions',
            '.table-empty-row td',
            '.status-pill',
        ]:
            with self.subTest(selector=selector):
                self.assertIn(selector, css)

    def test_shared_pattern_templates_have_no_mojibake(self):
        from pathlib import Path
        for name in [
            'templates/components/data_table.html',
            'templates/components/form_fieldset.html',
            'templates/components/confirm_panel.html',
            'templates/components/page_header.html',
            'templates/components/filter_bar.html',
            'templates/errors/page.html',
        ]:
            with self.subTest(name=name):
                text = Path(name).read_text(encoding='utf-8')
                self.assertNotIn('�', text)
                self.assertNotIn('\u00c2', text)
