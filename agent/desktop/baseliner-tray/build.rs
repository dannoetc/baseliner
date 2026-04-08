fn main() {
    if std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default() == "windows" {
        let mut res = winres::WindowsResource::new();
        res.set_icon("baseliner-tray.ico");
        res.set_manifest(include_str!("manifest.xml"));
        res.compile().expect("failed to compile Windows resources");
    }
}
