"""No real data or installed browser needed for the report unit tests."""
import unittest, sys, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import reports as R, store as S

class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.enterContext(patch.multiple(S,HOME=self.home, DATA=self.home/'Data',DB=self.home/'Data/library.sqlite3'))
        S.init()
        self.doc = {'title':'修订演示','sections':[{'kind':'node','title':'前后代','rows':[{'label':'局限','value':'保留评价'}]}]}
    def test_mask(self):
        for example in [r'X:\example\PRIVATE\sample.pptx','file:///tmp/PRIVATE','/tmp/PRIVATE',r'\\test\PRIVATE\a',r'./PRIVATE/a.py','X%3A%2FPRIVATE%2Ftest', '~~~js\nPRIVATE\n~~~']:
            self.assertNotIn('PRIVATE',R.clean('说明\n'+example))
        for allowed in ('https://github.com/example/demo','DOI 10.1000/test','47 / 50','已核对'):
            self.assertEqual(R.clean(allowed),allowed)
    def test_no_attachment_or_active_html(self):
        self.doc.update(files=['PRIVATE'],path='PRIVATE',subtitle='<img src="forbidden">')
        self.doc['sections'][0]['rows'][0]['slides']='PRIVATE'
        page=R.markup(R.sanitize(self.doc),1,S.now())
        for value in ('<img','PRIVATE'):self.assertNotIn(value,page)
        self.assertIn('保留评价',page)
    def test_versions(self):
        one=R.dispatch(dict(op='reportSave',report=self.doc))
        def pdf(r,v,at,dest):dest.write_bytes(b'fixture')
        self.doc['title']='已修改'
        with patch.object(R,'print_pdf',side_effect=pdf):
            two=R.dispatch(dict(op='reportSave',group=one['group'],report=self.doc,pdf=True))
        self.assertEqual(two['version'],2)
        self.assertTrue(two['exists'])
        self.assertEqual(R.dispatch(dict(op='reportGet',id=one['id']))['title'],'修订演示')
        R.dispatch(dict(op='reportRemove',id=two['id']))
        self.assertEqual(len(R.dispatch(dict(op='reports'))),1)
        self.assertEqual(len(list((self.home/'Exports').glob('*.pdf'))),1)
        self.assertEqual(S.load()['rev'],0)
    def test_print_failure_no_fake_history(self):
        with patch.object(R,'print_pdf',side_effect=ValueError('print failed')),self.assertRaises(ValueError):
            R.dispatch(dict(op='reportSave',report=self.doc,pdf=True))
        self.assertEqual(R.dispatch(dict(op='reports')),[])
    def test_empty_and_malformed(self):
        for d in ({},{'title':'x','sections':[]},{'title':'z'*161,'sections':[{}]}):
            with self.assertRaises(ValueError):R.sanitize(d)

