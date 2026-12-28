import sys,struct,unittest,tempfile,types
from pathlib import Path
sys.dont_write_bytecode=True; sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parent.parent/'graphics'))
import golden_cut as c, golden_graphics as g
dsc,cd=c.dsc,c.cache_dylib
BASE=0x7ff800000000; P='/System/Library/Extensions/'+g.METAL+'/Contents/MacOS/AppleIntelKBLGraphicsMTLDriver'
def seg(name,vm,size,sects=()):
    s=dsc.Segment(struct.pack('<II',0x19,72)+bytes(64)); s.name,s.vmaddr,s.vmsize,s.fileoff,s.filesize=name,vm,size,vm-BASE,size; s.initprot=s.maxprot=3
    for n,a,z in sects:
        x=dsc.Section(bytes(80)); x.name,x.segment,x.addr,x.size,x.offset=n,name,a,z,a-BASE; s.sections.append(x)
    return s
def cache(gap=0x6000,info=True):
    d=Path(tempfile.mkdtemp()); size=0x20000; b=bytearray(size); b[:15]=b'dyld_v1x86_64h\0'
    struct.pack_into('<II',b,0x10,0x200,1); struct.pack_into('<Q',b,0xE0,BASE); struct.pack_into('<II',b,0x188,0x300,0)
    struct.pack_into('<II',b,0x1C0,0x400,1); struct.pack_into('<QQ',b,0x1D0,0x800,128); struct.pack_into('<I',b,0x800,2)
    struct.pack_into('<QQQII',b,0x200,BASE,size,0,7,7); struct.pack_into('<II',b,0x138,0x240,1); struct.pack_into('<QQQQQQII',b,0x240,BASE,size,0,0,0,0,7,7)
    img=BASE+0x4000; struct.pack_into('<QQQII',b,0x400,img,0,0,0x1000,0); b[0x1000:0x1000+len(P)]=P.encode()
    dc=img+0x2000+gap; ii=dc+0x5c8
    segs=[seg('__TEXT',img,0x2000,[('__text',img+0x1000,0x100),('__const',img+0x1100,16),('__cstring',img+0x1200,16)]),
          seg('__DATA_CONST',dc,0x1000,([('__objc_imageinfo',ii,8)] if info else [])+[('__const',dc+0x100,32)]),
          seg('__LINKEDIT',BASE+0x18000,0x1000)]
    name=P.encode()+b'\0'; name+=b'\0'*(-len(name)%8)
    trie=cd.build_trie({'_x':(0,0x1000)}); b[0x18000:0x18000+len(trie)]=trie
    cmds=[s.pack() for s in segs]+[struct.pack('<IIIIII',0xD,24+len(name),24,1,0x10000,0x10000)+name,struct.pack('<IIII',0x80000033,16,0x18000,len(trie)),struct.pack('<II',0x1B,24)+bytes(range(16)),struct.pack('<IIIIII',0x32,24,1,0x1a0000,0x1a0000,0)]
    body=b''.join(cmds); b[0x4000:0x4000+32]=struct.pack('<IiiIIIII',0xFEEDFACF,g.X86_64,8,6,len(cmds),len(body),0x80000085,0); b[0x4020:0x4020+len(body)]=body
    if info: struct.pack_into('<II',b,ii-BASE,0,0x49)
    (d/'dyld_shared_cache_x86_64h').write_bytes(b); return d
def layout(data):
    n,at,o=struct.unpack_from('<I',data,16)[0],32,[]
    for _ in range(n):
        cmd,sz=struct.unpack_from('<II',data,at)
        if cmd==0x19: o.append(dsc.Segment(data[at:at+sz]))
        at+=sz
    return o
class T(unittest.TestCase):
    def test_bug_then_fix(s):
        d=cache(); o=d/'plain'; cd.extract(d,g.ARCH,P,o)
        with s.assertRaises(LookupError): c.unmapped_info(o.read_bytes())      # the crash of 26 December
        f=d/'ours'; r=c.cut(d,g.ARCH,P,f); data=f.read_bytes()
        s.assertEqual(c.unmapped_info(data),struct.pack('<II',0,0x40)); s.assertEqual(r['stats']['imageinfo_copies'],1)
        L=layout(data); s.assertEqual([x.name for x in L],['__TEXT','__DATA_INFO','__DATA_CONST','__LINKEDIT'])
        for a,b in zip(L,L[1:]): s.assertLessEqual(a.end,b.vmaddr); s.assertEqual(a.fileoff+a.filesize,b.fileoff)
        s.assertEqual(L[-1].fileoff+L[-1].filesize,len(data)); s.assertIs(cd.Extraction,cd.Extraction); s.assertIsNot(cd.Extraction,c.Extraction)
        real=[x for x in L[2].sections if x.name=='__objc_imageinfo'][0]; s.assertEqual(data[real.offset:real.offset+8],struct.pack('<II',0,0x40))
        pass
    def test_no_gap(s):
        d=cache(0); r=c.cut(d,g.ARCH,P,d/'o'); s.assertNotIn('imageinfo_copies',r['stats'])
    def test_no_objc(s):
        d=cache(info=False); r=c.cut(d,g.ARCH,P,d/'o'); s.assertNotIn('imageinfo_copies',r['stats'])
    def test_paths(s):
        d=cache(); k=g.Cutter(); s.assertEqual(k.paths(d,'/System/Library/Extensions/'+g.METAL+'/'),[P]); s.assertEqual(k.paths(d,'/no/'),[]); k.cut(d,P,d/'o')
        with s.assertRaises(g.Stop): k.cut(d,'/nope',d/'o')
if __name__=='__main__': unittest.main()
