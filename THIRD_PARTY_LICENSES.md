# Third-Party Licenses and Attributions

DopamineBH contains original code by Pepituwu (MIT License) alongside code adapted from the following open-source projects. No Ubisoft or Blue Mammoth Games code, binaries, artwork, soundbanks, or assets are included in this repository; users convert their own legal Brawlhalla installation locally on their own machine.

---

## Saorax — bifrost, bh-client & bifrost-app (MIT License)

Portions of the ActionScript-to-Haxe conversion tools, Flash/AIR runtime layer, Heaps display/Stage3D engine, symbol maps, and FRE/ANE bridge concepts are adapted from [Saorax/bifrost](https://github.com/Saorax/bifrost) (`main` and `engine` branches), [Saorax/bh-client](https://github.com/Saorax/bh-client), and [Saorax/bifrost-app](https://github.com/Saorax/bifrost-app).

```
MIT License

Copyright (c) 2026 Saorax

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## HashLink, Heaps.io & OpenFL / Lime (MIT License)

Downloaded locally by `pipeline/toolchain.py` at build time (not committed to this repository).
- HashLink: Copyright (c) Haxe Foundation (MIT License)
- Heaps: Copyright (c) Nicolas Cannasse & Heaps contributors (MIT License)
- OpenFL & Lime: Copyright (c) OpenFL / Lime contributors (MIT License)

---

## stb_image_write.h (Public Domain / MIT)

`native/third_party/stb_image_write.h` by Sean Barrett — dual-licensed Public Domain (Unlicense) / MIT License.

---

## Bespoke Sans font (ITF Free Font License): not redistributed

DopamineBH Studio uses Bespoke Sans Bold and Extrabold by the Indian Type Foundry. Bespoke is a trademark of the Indian Type Foundry; the font is Copyright 2017-2021 Indian Type Foundry. Its license does not allow redistribution through a repository, so the font is **not** included here. `dopamine.py setup` downloads each user's own copy from [Fontshare](https://www.fontshare.com/fonts/bespoke-sans) into the ignored `.tools/fonts/bespoke-sans/` folder, next to the license text (`FFL.txt`).

## Nunito font (SIL Open Font License 1.1)

DopamineBH Studio bundles the Bold and Black weights of [Nunito](https://github.com/googlefonts/nunito) (Copyright 2014 The Nunito Project Authors) in `launcher/core/assets/fonts/`. It is the fallback font when Bespoke Sans has not been downloaded. The full license text ships next to the fonts in `launcher/core/assets/fonts/OFL.txt`.
