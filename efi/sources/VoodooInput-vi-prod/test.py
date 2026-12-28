"""Exercise the patched helper with a mock boot-argument reader."""
import pathlib, tempfile, subprocess
src = pathlib.Path('VoodooInput/VoodooInput.cpp').read_text()
body = src.split('int VoodooInputGetProductId() {',1)[1].split('\n}',1)[0]
code = """
#include "VoodooInputIDs.hpp"
#include <cstring>
#include <cassert>
int version_major, value;
bool present;
bool PE_parse_boot_argn(const char *name, void *out, size_t len) {
    assert(!strcmp(name,"vi-prod") && len == sizeof(value));
    if (present) memcpy(out,&value,len);
    return present;
}
int VoodooInputGetProductId() {
""" + body + """
}
int main() {
    const int values[] = {-1,0,1,2,3,99};
    for (version_major=14; version_major<=28; ++version_major) {
        int upstream = version_major >= 21 ? 641 : 626;
        present=false;
        assert(VoodooInputGetProductId()==upstream);
        present=true;
        for (int v : values) {
            value=v;
            assert(VoodooInputGetProductId()==(v==1 ? 641 : v==2 ? 626 : upstream));
        }
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe=tmp+'/check'
    subprocess.run(['c++','-std=c++11','-IVoodooInput','-x','c++','-','-o',exe],input=code,text=True,check=True)
    subprocess.run([exe],check=True)
print('105 selector cases passed with mocked kernel inputs')
