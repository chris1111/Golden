# Golden theme for OpenCore

The finished theme is in `parts/OC/Resources/Image/chris1111/Golden`. To use it in another EFI, copy
that folder to the same place and set `Misc` > `Boot` > `PickerVariant` to `chris1111\Golden`.

`draw_theme.py` draws the background and the selection at 1x and 2x, and copies `Apple27.icns` and `ExtApple27.icns`
from this folder, over the icons of another theme:

```sh
pip install cairocffi
python3 draw_theme.py Flavours-TahoeStyle Golden
```
