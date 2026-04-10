use image::{imageops, DynamicImage, RgbaImage};
use std::mem::size_of;
use std::path::Path;
use windows::Win32::Foundation::HWND;
use windows::Win32::Graphics::Gdi::{
    CreateBitmap, CreateDIBSection, DeleteObject, GetDC, ReleaseDC, BITMAPINFO,
    BITMAPINFOHEADER, BI_RGB, DIB_RGB_COLORS, HGDIOBJ, RGBQUAD,
};
use windows::Win32::UI::WindowsAndMessaging::{
    CreateIconIndirect, HICON, ICONINFO, IDI_APPLICATION, LoadIconW,
};

fn load_png(path: &Path) -> Option<DynamicImage> {
    image::ImageReader::open(path)
        .ok()
        .and_then(|r| r.decode().ok())
}

fn to_grayscale_rgba(img: &RgbaImage) -> RgbaImage {
    let mut out = img.clone();
    for px in out.pixels_mut() {
        let lum = (0.299 * px[0] as f32 + 0.587 * px[1] as f32 + 0.114 * px[2] as f32) as u8;
        px[0] = lum;
        px[1] = lum;
        px[2] = lum;
        // alpha unchanged
    }
    out
}

/// Convert an RGBA image to an HICON. Returns None on failure.
pub fn rgba_to_hicon(img: &RgbaImage) -> Option<HICON> {
    let w = img.width() as i32;
    let h = img.height() as i32;
    let pixels = img.as_raw();

    unsafe {
        let hdc = GetDC(HWND::default());

        let bmi = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: w,
                biHeight: -h, // top-down
                biPlanes: 1,
                biBitCount: 32,
                biCompression: BI_RGB.0,
                ..Default::default()
            },
            bmiColors: [RGBQUAD::default()],
        };

        let mut pbits: *mut std::ffi::c_void = std::ptr::null_mut();
        let hbm_color = CreateDIBSection(
            hdc,
            &bmi,
            DIB_RGB_COLORS,
            &mut pbits,
            None,
            0,
        )
        .ok()?;

        // Copy RGBA → BGRA into the DIB
        let dst =
            std::slice::from_raw_parts_mut(pbits as *mut u8, (w * h * 4) as usize);
        for (i, chunk) in pixels.chunks_exact(4).enumerate() {
            dst[i * 4]     = chunk[2]; // B
            dst[i * 4 + 1] = chunk[1]; // G
            dst[i * 4 + 2] = chunk[0]; // R
            dst[i * 4 + 3] = chunk[3]; // A
        }

        ReleaseDC(HWND::default(), hdc);

        // Mask bitmap: all zeros — alpha in the 32-bit color bitmap handles transparency
        let mask_row_bytes = ((w + 31) / 32) * 4;
        let mask_size = (mask_row_bytes * h) as usize;
        let mask_zeros = vec![0u8; mask_size];
        let hbm_mask = CreateBitmap(w, h, 1, 1, Some(mask_zeros.as_ptr() as *const _));
        if hbm_mask.is_invalid() {
            let _ = DeleteObject(HGDIOBJ(hbm_color.0));
            return None;
        }

        let icon_info = ICONINFO {
            fIcon: windows::Win32::Foundation::BOOL(1),
            xHotspot: 0,
            yHotspot: 0,
            hbmMask: hbm_mask,
            hbmColor: hbm_color,
        };

        let hicon = CreateIconIndirect(&icon_info).ok();

        let _ = DeleteObject(HGDIOBJ(hbm_color.0));
        let _ = DeleteObject(HGDIOBJ(hbm_mask.0));

        hicon
    }
}

fn fallback_icon() -> HICON {
    unsafe {
        LoadIconW(None, IDI_APPLICATION).unwrap_or_default()
    }
}

/// Returns (color_icon, gray_icon). Both must be destroyed with DestroyIcon when done.
pub fn load_tray_icons(exe_dir: &Path) -> (HICON, HICON) {
    let png_path = exe_dir.join("baseliner_assets").join("tray_logo.png");

    if let Some(img) = load_png(&png_path) {
        let sized = img
            .resize(32, 32, imageops::FilterType::Lanczos3)
            .to_rgba8();
        let gray = to_grayscale_rgba(&sized);

        let color_icon = rgba_to_hicon(&sized).unwrap_or_else(fallback_icon);
        let gray_icon = rgba_to_hicon(&gray).unwrap_or_else(fallback_icon);
        return (color_icon, gray_icon);
    }

    let fb = fallback_icon();
    (fb, fb)
}
