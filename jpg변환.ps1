# JPG 캐릭터 이미지의 흰 배경을 지우고 투명 PNG로 저장 (퇴근캐릭터.pyw가 자동으로 호출)
# 사용법: powershell -File jpg변환.ps1 <원본.jpg> <결과.png>
param([string]$Src, [string]$Dst)

Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;

public static class BgRemover {
    // 흰색에 가까운지: 가장 어두운 채널이 밝고, 채널 간 차이가 작음
    static bool Whiteish(byte[] p, int i, int minV, int spread) {
        int b = p[i], g = p[i + 1], r = p[i + 2];
        int mn = Math.Min(r, Math.Min(g, b)), mx = Math.Max(r, Math.Max(g, b));
        return mn >= minV && mx - mn <= spread;
    }

    public static void Run(string src, string dst) {
        using (var orig = new Bitmap(src))
        using (var bmp = new Bitmap(orig.Width, orig.Height, PixelFormat.Format32bppArgb)) {
            using (var gr = Graphics.FromImage(bmp)) gr.DrawImage(orig, 0, 0, orig.Width, orig.Height);
            int w = bmp.Width, h = bmp.Height;
            var rect = new Rectangle(0, 0, w, h);
            var data = bmp.LockBits(rect, ImageLockMode.ReadWrite, PixelFormat.Format32bppArgb);
            var px = new byte[data.Stride * h];
            Marshal.Copy(data.Scan0, px, 0, px.Length);
            int stride = data.Stride;

            // 1) 테두리에서 시작해 이어진 흰 배경만 채우기 (캐릭터 안쪽 흰 부분은 유지)
            var bg = new bool[w * h];
            var q = new Queue<int>();
            Action<int, int> seed = (x, y) => {
                int k = y * w + x;
                if (!bg[k] && Whiteish(px, y * stride + x * 4, 225, 30)) { bg[k] = true; q.Enqueue(k); }
            };
            for (int x = 0; x < w; x++) { seed(x, 0); seed(x, h - 1); }
            for (int y = 0; y < h; y++) { seed(0, y); seed(w - 1, y); }
            int[] dx = { 1, -1, 0, 0 }, dy = { 0, 0, 1, -1 };
            while (q.Count > 0) {
                int k = q.Dequeue(), cx = k % w, cy = k / w;
                for (int d = 0; d < 4; d++) {
                    int nx = cx + dx[d], ny = cy + dy[d];
                    if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
                    int nk = ny * w + nx;
                    if (!bg[nk] && Whiteish(px, ny * stride + nx * 4, 225, 30)) { bg[nk] = true; q.Enqueue(nk); }
                }
            }

            // 2) 배경과 맞닿은 밝은 테두리(흰 번짐) 2겹 더 깎기
            for (int pass = 0; pass < 2; pass++) {
                var add = new List<int>();
                for (int y = 1; y < h - 1; y++)
                    for (int x = 1; x < w - 1; x++) {
                        int k = y * w + x;
                        if (bg[k]) continue;
                        if ((bg[k - 1] || bg[k + 1] || bg[k - w] || bg[k + w]) &&
                            Whiteish(px, y * stride + x * 4, 190, 60)) add.Add(k);
                    }
                foreach (int k in add) bg[k] = true;
            }

            for (int k = 0; k < w * h; k++)
                if (bg[k]) px[(k / w) * stride + (k % w) * 4 + 3] = 0;

            Marshal.Copy(px, 0, data.Scan0, px.Length);
            bmp.UnlockBits(data);

            // 3) 남은 캐릭터 영역에 맞게 여백 잘라내기
            int x0 = w, y0 = h, x1 = -1, y1 = -1;
            for (int k = 0; k < w * h; k++)
                if (!bg[k]) {
                    int x = k % w, y = k / w;
                    if (x < x0) x0 = x; if (x > x1) x1 = x;
                    if (y < y0) y0 = y; if (y > y1) y1 = y;
                }
            if (x1 < 0) { bmp.Save(dst, ImageFormat.Png); return; }
            int m = 2;
            var crop = Rectangle.FromLTRB(Math.Max(0, x0 - m), Math.Max(0, y0 - m),
                                          Math.Min(w, x1 + 1 + m), Math.Min(h, y1 + 1 + m));
            using (var outBmp = bmp.Clone(crop, PixelFormat.Format32bppArgb))
                outBmp.Save(dst, ImageFormat.Png);
        }
    }
}
'@

[BgRemover]::Run($Src, $Dst)
