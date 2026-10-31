#!/usr/bin/env python3
"""生成赛博朋克风格的应用图标"""
import math
import struct
import zlib

def create_icon_png(size, filename):
    """创建指定尺寸的 PNG 图标（赛博朋克风格）"""
    width = size
    height = size

    # 创建像素数据
    pixels = bytearray()

    # 颜色定义
    bg_dark = (10, 10, 20, 255)
    neon_cyan = (0, 240, 255, 255)
    neon_magenta = (255, 0, 255, 255)
    neon_yellow = (255, 242, 0, 255)
    neon_green = (5, 255, 161, 255)

    cx = width / 2
    cy = height / 2
    radius = width * 0.38

    for y in range(height):
        for x in range(width):
            dx = x - cx
            dy = y - cy
            dist = math.sqrt(dx * dx + dy * dy)

            # 背景渐变（径向）
            bg_factor = dist / (width * 0.7)
            bg_factor = min(1.0, bg_factor)
            r = int(bg_dark[0] * (1 - bg_factor * 0.3))
            g = int(bg_dark[1] * (1 - bg_factor * 0.3))
            b = int(bg_dark[2] * (1 - bg_factor * 0.5))
            a = 255

            # 六边形/菱形外框（带切角的方形）
            cut = width * 0.12
            in_border = False
            border_thickness = max(2, width * 0.025)

            # 切角矩形形状
            if (cut <= x <= width - cut and y <= height - cut) or \
               (cut <= y <= height - cut and x <= width - cut):
                if dist < radius + border_thickness and dist > radius - border_thickness:
                    in_border = True

            if in_border:
                # 霓虹边框 - 青色到品红渐变（从上到下）
                t = y / height
                r = int(neon_cyan[0] * (1 - t) + neon_magenta[0] * t)
                g = int(neon_cyan[1] * (1 - t) + neon_magenta[1] * t)
                b = int(neon_cyan[2] * (1 - t) + neon_magenta[2] * t)

            # 内部图案：连接的节点（关系图谱风格）
            if dist < radius - border_thickness:
                # 内部深色背景
                r, g, b, a = 15, 15, 30, 255

                # 画几个节点圆
                nodes = [
                    (cx - radius * 0.3, cy - radius * 0.25, radius * 0.12, neon_cyan),
                    (cx + radius * 0.3, cy - radius * 0.15, radius * 0.1, neon_magenta),
                    (cx, cy + radius * 0.2, radius * 0.11, neon_yellow),
                    (cx - radius * 0.15, cy + radius * 0.35, radius * 0.08, neon_green),
                ]

                # 检查是否在节点上
                on_node = False
                for (nx, ny, nr, color) in nodes:
                    nd = math.sqrt((x - nx) ** 2 + (y - ny) ** 2)
                    if nd < nr:
                        r, g, b = color[0], color[1], color[2]
                        on_node = True
                        break
                    # 节点发光效果
                    if nd < nr * 2:
                        glow = 1 - (nd - nr) / nr
                        r = int(r + color[0] * glow * 0.5)
                        g = int(g + color[1] * glow * 0.5)
                        b = int(b + color[2] * glow * 0.5)

                if not on_node:
                    # 画连接线
                    connections = [
                        (0, 1), (0, 2), (1, 2), (2, 3), (0, 3)
                    ]
                    for (i, j) in connections:
                        x1, y1, _, _ = nodes[i]
                        x2, y2, _, _ = nodes[j]

                        # 点到线段距离
                        line_len = math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
                        if line_len > 0:
                            t = max(0, min(1, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / (line_len * line_len)))
                            px = x1 + t * (x2 - x1)
                            py = y1 + t * (y2 - y1)
                            dist_to_line = math.sqrt((x - px) ** 2 + (y - py) ** 2)

                            line_thickness = max(1.5, width * 0.012)
                            if dist_to_line < line_thickness:
                                # 线条颜色混合
                                color_i = nodes[i][3]
                                color_j = nodes[j][3]
                                line_r = int(color_i[0] * (1 - t) + color_j[0] * t)
                                line_g = int(color_i[1] * (1 - t) + color_j[1] * t)
                                line_b = int(color_i[2] * (1 - t) + color_j[2] * t)
                                r = int(r * 0.3 + line_r * 0.7)
                                g = int(g * 0.3 + line_g * 0.7)
                                b = int(b * 0.3 + line_b * 0.7)

            # 切角效果（四个角切掉）
            corner_cut = width * 0.15
            in_shape = True
            if x < corner_cut and y < corner_cut - x + corner_cut:
                # 左上角
                if x + y < corner_cut:
                    in_shape = False
            elif x > width - corner_cut and y < corner_cut - (width - x) + corner_cut:
                # 右上角
                if (width - x) + y < corner_cut:
                    in_shape = False
            elif x < corner_cut and y > height - corner_cut + x - corner_cut:
                # 左下角
                if x + (height - y) < corner_cut:
                    in_shape = False
            elif x > width - corner_cut and y > height - corner_cut + (width - x) - corner_cut:
                # 右下角
                if (width - x) + (height - y) < corner_cut:
                    in_shape = False

            if not in_shape:
                a = 0

            pixels.extend([r, g, b, a])

    # 生成 PNG
    def make_png(width, height, pixels):
        def chunk(chunk_type, data):
            c = chunk_type + data
            crc = struct.pack('>I', zlib.crc32(c) & 0xffffffff)
            return struct.pack('>I', len(data)) + c + crc

        sig = b'\x89PNG\r\n\x1a\n'
        ihdr = struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)

        raw = bytearray()
        for y in range(height):
            raw.append(0)  # filter
            raw.extend(pixels[y * width * 4:(y + 1) * width * 4])

        idat = zlib.compress(bytes(raw))
        return sig + chunk(b'IHDR', ihdr) + chunk(b'IDAT', idat) + chunk(b'IEND', b'')

    png_data = make_png(width, height, bytes(pixels))
    with open(filename, 'wb') as f:
        f.write(png_data)

    print(f"Created: {filename} ({size}x{size})")


def create_icns():
    """创建 .icns 图标文件"""
    import os
    import tempfile

    tmpdir = tempfile.mkdtemp()
    iconset = os.path.join(tmpdir, 'icon.iconset')
    os.makedirs(iconset)

    sizes = [
        (16, 'icon_16x16.png'),
        (32, 'icon_16x16@2x.png'),
        (32, 'icon_32x32.png'),
        (64, 'icon_32x32@2x.png'),
        (128, 'icon_128x128.png'),
        (256, 'icon_128x128@2x.png'),
        (256, 'icon_256x256.png'),
        (512, 'icon_256x256@2x.png'),
        (512, 'icon_512x512.png'),
        (1024, 'icon_512x512@2x.png'),
    ]

    for size, filename in sizes:
        filepath = os.path.join(iconset, filename)
        create_icon_png(size, filepath)

    # 使用 iconutil 生成 icns
    icns_path = os.path.join(tmpdir, 'AppIcon.icns')
    os.system(f'iconutil -c icns "{iconset}" -o "{icns_path}" 2>/dev/null')

    if os.path.exists(icns_path):
        return icns_path, tmpdir
    return None, tmpdir


if __name__ == '__main__':
    import shutil
    import os

    # 创建图标
    icns_path, tmpdir = create_icns()

    if icns_path:
        # 复制到 Resources 目录
        app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        resources_dir = os.path.join(app_dir, 'CRM.app', 'Contents', 'Resources')
        os.makedirs(resources_dir, exist_ok=True)

        dest = os.path.join(resources_dir, 'AppIcon.icns')
        shutil.copy2(icns_path, dest)
        print(f"\n✅ 图标已生成: {dest}")
    else:
        # 如果 iconutil 不可用，至少创建一个 1024 的 png
        png_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'AppIcon.png')
        create_icon_png(1024, png_path)
        print(f"\n⚠️  无法生成 icns，已生成 PNG: {png_path}")

    # 清理临时目录
    shutil.rmtree(tmpdir, ignore_errors=True)
