import sys,json,struct,unittest,tempfile,zipfile,io,plistlib,os,random
from pathlib import Path
sys.dont_write_bytecode=True; sys.path.insert(0,str(Path(__file__).resolve().parent)); sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'graphics'))
import golden_ipsw as z, golden_check as k
from vectors import make; V=make()
def aea(resp,body):
    e=b'com.apple.wkms.fcs-response\0'+resp.encode(); u=b'com.apple.wkms.fcs-key-url\0https://x'
    d=b''.join(struct.pack('<I',len(x)+4)+x for x in(e,u)); return b'AEA1'+struct.pack('<II',1,len(d))+d+body
class T(unittest.TestCase):
    def test_aes(s): s.assertEqual(z.aes256(bytes(range(32)),bytes.fromhex('00112233445566778899aabbccddeeff')).hex(),'8ea2b7ca516745bfeafc49904b496089')
    def test_rfc9180_public(s):   # DHKEM(P-256) vector A.3: skRm -> pkRm
        sk=0xf3ce7fdae57e1a310d87f1ebbde6f328be0a99cdbcadf4d6589cf29de4b8ffd2
        s.assertEqual(z.encode(z.multiply(sk,z.G)).hex(),'04fe8c19ce0905191ebc298a9245792531f26f0cece2460639e8bc39cb7f706a826a779b4cf969b8a0e539c7f62fb3d30ad6aa8f80e30f1d128aafd68a2ce72ea0')
    def test_keys(s):
        for v in V: s.assertEqual(z.archive_key(z.auth_data(io.BytesIO(aea(v['resp'],b'x'))),v['pem']).hex(),v['key'])
        with s.assertRaises(ValueError): z.archive_key({'com.apple.wkms.fcs-response':V[0]['resp']},V[1]['pem'])
    def build(s,enc=True,short=False):
        d=Path(tempfile.mkdtemp()); f=d/'stick'; f.mkdir(); body=os.urandom(70000); v=V[0]; n='090.dmg.aea'
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as q:
            q.writestr('junk',os.urandom(5000)); q.writestr('BuildManifest.plist',plistlib.dumps({'BuildIdentities':[{'Manifest':{}},{'Manifest':{k.CRYPTEX:{'Info':{'Path':n}}}}]})); q.writestr(n,aea(v['resp'],body) if enc else body)
        b=b.getvalue(); ps=[]
        for i,o in enumerate(range(0,len(b),9973)): c=b[o:o+9973]; (f/('ipsw.%03d'%i)).write_bytes(c[:-1] if short and i==2 else c); ps.append({'bytes':len(c),'sha256':''})
        (f/'payload.json').write_text(json.dumps(dict(kind='stela_restore_payload',product_version='27.2',product_build='26B123',identities=[{'index':1}],layout={'kind':'pieces','pieces':ps},aea_keys=[{'member':n,'key_pem':v['pem']}])))
        w=d/'work'; w.mkdir(); return f,w,body
    def test_stick(s):
        import base64; f,w,body=s.build(); calls=[]
        def run(*a): calls.append(a); Path(a[a.index('-o')+1]).write_bytes(Path(a[a.index('-i')+1]).read_bytes()[-len(body):])
        k.run=run; k.say=lambda *a:None; m,disk=k.image(f,w); s.assertEqual(disk.read_bytes(),body); s.assertEqual(calls[0][-1],'base64:'+base64.b64encode(bytes.fromhex(V[0]['key'])).decode())
    def test_plain(s): f,w,body=s.build(enc=False); k.say=lambda *a:None; s.assertEqual(k.image(f,w)[1].read_bytes(),body)
    def test_short(s):
        f,w,_=s.build(short=True)
        with s.assertRaisesRegex(ValueError,'incomplete'): k.image(f,w)
    def test_compare(s):
        class I:
            def __init__(s,e,d=()): s.e,s.dylibs=e,d
            def exports(s): return dict.fromkeys(s.e)
        class C:
            i={'/A':I(['_a'],[(k.dsc.LC_REEXPORT_DYLIB,'/B'),(0xC,'/D')]),'/B':I(['_b'],[(k.dsc.LC_REEXPORT_DYLIB,'/A')]),'/D':I(['_d'])}
            def image(s,p):
                if p not in s.i: raise LookupError(p)
                return s.i[p]
        dep=lambda p,w=False:dict(path=p,weak=w)
        r=k.compare(C(),dict(dependencies=[dep('/A'),dep('/X'),dep('/W',True)],binds={'/A':['_a','_b','_d'],'/X':['_x']}))
        s.assertEqual(r,(4,['/X'],{'/A':['_d']})); t=k.report(dict(product_version='27.2',product_build='B'),{'M':r}); s.assertIn('_d',t); s.assertIn('/X',t); s.assertIn('some things',t)
        s.assertIn('everything',k.report(dict(product_version='27.2',product_build='B'),{'M':(3,[],{})}))
if __name__=='__main__': unittest.main()
