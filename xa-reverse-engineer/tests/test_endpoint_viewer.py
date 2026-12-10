"""Exercise endpoint selection and captured details in an offline real browser."""
from pathlib import Path
import importlib.util
import json
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import xa_re as core
import telemetry
import viewer
import endpoint_details

BROWSERS=[Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'),Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')]


class EndpointViewerBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        browser=next((p for p in BROWSERS if p.is_file()),None)
        if not browser or importlib.util.find_spec('playwright') is None:
            raise unittest.SkipTest('Optional local browser/Playwright unavailable')
        from playwright.sync_api import sync_playwright
        cls.engine=sync_playwright().start()
        cls.browser=cls.engine.chromium.launch(executable_path=str(browser),headless=True,args=['--disable-background-networking','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND'])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.engine.stop()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        source=self.root/'source';source.mkdir()
        (source/'fixture.txt').write_text('Authored source fixture',encoding='utf-8')
        self.case=core.init_case(source,'Inspect authored endpoint',self.root/'reviews')
        evidence=self.root/'flow.txt';evidence.write_text('Authored source flow',encoding='utf-8')
        self.eid=core.add_evidence(self.case,evidence,'source-static','Authored endpoint flow')['id']
        core.add_finding(self.case,{'id':'F-endpoint','category':'telemetry','title':'Authored endpoint','summary':'Authored identity report','status':'observed','confidence':'high','sensitivity':'public','evidence_ids':[self.eid],'artifact_ids':[]})
        self.secret='EXAMPLE-synthetic-header-body-secret-97'
        self.manifest=self.root/'manifest.json'
        self.manifest.write_text(json.dumps({'schema_version':1,'scope':'Authored fixture only','endpoints':[{
            'id':'EP-authored','title':'Authored report endpoint','url':'https://example.invalid/report','method':'POST',
            'purpose':'Authored report','provenance':'source-static','status':'source-supported','sensitivity':'public',
            'finding_ids':['F-endpoint'],'evidence_ids':[self.eid],
            'data_fields':[{'name':'content_id','description':'Authored character identifier field'}],
            'headers':[{'name':'Authorization','source':'Authored header fixture','sensitivity':'restricted','value':self.secret}],
            'triggers':['Authored timer'],'conditions':['Authored lifecycle guard'],'transport':'HTTPS fixture',
            'locators':['fixture.txt:1'],'limitations':['Not real traffic'],
        }]}),encoding='utf-8')
        self.context=self.browser.new_context()
        self.addCleanup(self.context.close)
        self.requests=[]
        self.page=self.context.new_page()
        self.page.on('request',lambda request:self.requests.append(request.url) if request.url.startswith(('http:','https:')) else None)

    def capture(self):
        path=self.root/'fixture.har'
        hostile='</script><img src="https://example.invalid/should-never-load">'
        path.write_text(json.dumps({'log':{'entries':[{
            'startedDateTime':'2026-10-25T12:00:00Z','time':12.5,
            'request':{'method':'POST','url':'https://example.invalid/report?key='+self.secret,
                'headers':[{'name':'Authorization','value':self.secret}],
                'queryString':[{'name':'key','value':self.secret}],
                'postData':{'mimeType':'application/json','text':json.dumps({'content_id':self.secret,'hostile':hostile})}},
            'response':{'status':201,'headers':[{'name':'X-Fixture','value':'authored-response'}],
                'content':{'mimeType':'application/json','text':'{"stored":true}'}},
            'timings':{'wait':12.5},
        }]}}),encoding='utf-8')
        telemetry.import_capture(self.case,path,format_name='har')

    def open_endpoint(self,redacted=False):
        endpoint_details.build(self.case,self.manifest)
        output=viewer.render_case(self.case,redact=redacted)
        self.page.goto(output.as_uri(),wait_until='load')
        self.page.locator('button[data-section="endpoints"]').click()
        self.page.locator('#tableBody > tr').filter(has_text='Authored report endpoint').first.click()
        self.assertIn('content_id',self.page.locator('#endpointExtras').inner_text())
        self.assertNotIn('[object Object]',self.page.locator('#detail').inner_text())
        return output

    def test_actual_request_response_details_expand_under_matching_endpoint(self):
        self.capture()
        self.open_endpoint()
        block=self.page.locator('#endpointExtras details').first
        block.locator('summary').click()
        text=block.inner_text()
        self.assertIn(self.secret,text)
        self.assertIn('authored-response',text)
        self.assertIn('201',text)
        self.assertEqual(self.page.locator('img').count(),0)
        self.assertFalse(self.requests)

    def test_redacted_endpoint_never_contains_private_capture_or_header_values(self):
        self.capture()
        output=self.open_endpoint(redacted=True)
        self.assertNotIn(self.secret,output.read_text(encoding='utf-8'))
        self.assertNotIn(self.secret,self.page.locator('#detail').inner_text())
        self.assertIn('Traffic capture details',self.page.locator('#endpointExtras').inner_text())
        self.assertFalse(self.requests)

    def test_static_schema_displays_without_inventing_a_captured_exchange(self):
        self.open_endpoint()
        row=endpoint_details.load_index(self.case)['endpoints'][0]
        self.assertEqual(row['capture_details'],[])
        self.assertEqual(row['capture_count'],0)
        self.assertIn(row['no_capture'],self.page.locator('#endpointExtras').inner_text())
        self.assertIn('Authored lifecycle guard',self.page.locator('#endpointExtras').inner_text())
        self.assertFalse(self.requests)


if __name__=='__main__':
    unittest.main()
