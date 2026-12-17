/* DevioFetch Landing Page — Theme Toggle, TH/EN i18n, Interactive Mockup & GitHub Release Lookup */

const GITHUB_REPO = "ArJoununthasone05/Project_Python";
const RELEASES_FALLBACK = `https://github.com/${GITHUB_REPO}/releases/latest`;

const TRANSLATIONS = {
  th: {
    nav_features: "ฟีเจอร์เด่น",
    nav_download: "ดาวน์โหลด",
    nav_howto: "วิธีใช้งาน",
    nav_faq: "คำถามที่พบบ่อย",
    hero_badge: "Windows 10 / 11 (64-bit) • ฟรี & โอเพนซอร์ส",
    hero_title: 'โหลดวิดีโอ <span class="gradient-text">4K &amp; MP3</span><br />เร็ว สะอาด ใช้งานง่ายในคลิกเดียว',
    hero_sub:
      "DevioFetch คือแอปเดสก์ท็อปสำหรับ Windows ที่ขับเคลื่อนด้วย yt-dlp และ FFmpeg รองรับการโหลดวิดีโอ YouTube / TikTok สูงสุด 4K, โหลดทั้งเพลย์ลิสต์, ยกเลิกกลางคันได้ทันที และรันบนเครื่องคุณเองเต็มสปีดโดยไม่มีโฆษณา",
    btn_download_installer: "ดาวน์โหลดตัวติดตั้ง (.exe)",
    btn_view_options: "เลือกแบบพกพา (Portable)",
    meta_free: "ใช้งานฟรี 100%",
    meta_noads: "ไม่มีโฆษณา / มัลแวร์",
    meta_speed: "เต็มสปีดเน็ตบ้าน",
    feat_kicker: "ฟีเจอร์ครบจบในแอปเดียว",
    feat_title: "ออกแบบมาเพื่อความเร็วและความเรียบง่าย",
    feat_sub: "ทำงานบนเครื่องของคุณโดยตรง ไม่ติดข้อจำกัดเซิร์ฟเวอร์ ไม่ลดคุณภาพไฟล์",
    f1_title: "ความละเอียดจริงสูงสุด 4K & MP3 320 kbps",
    f1_desc: "ดึงรายการความละเอียดจริงของคลิป (4K / 2K / 1080p 60fps / 720p) พร้อมประมาณขนาดไฟล์ก่อนโหลด หรือแยกเสียง MP3 ได้ทันที",
    f2_title: "โหลดทั้ง Playlist และระบบคิว",
    f2_desc: "วางลิงก์เพลย์ลิสต์ YouTube หรือหลายลิงก์พร้อมกัน ติ๊กเลือกเฉพาะคลิปที่ต้องการ แล้วปล่อยให้แอปทยอยโหลดจนครบ",
    f3_title: "กดยกเลิกได้ทุกเมื่อ + ล้างไฟล์ค้าง",
    f3_desc: "มีปุ่ม Cancel และ Stop Queue ให้หยุดการดาวน์โหลดกลางคันได้ทันที พร้อมลบไฟล์ชั่วคราว (.part / .ytdl) อัตโนมัติ",
    f4_title: "ค้นหาประวัติ & กดเล่นไฟล์ทันที",
    f4_desc: "เก็บประวัติพร้อมขนาดไฟล์ ค้นหา กรอง MP4/MP3 กดเล่นไฟล์ เปิดโฟลเดอร์ หรือโหลดซ้ำได้ในคลิกเดียว",
    f5_title: "รองรับ Browser Cookies & อัปเดต yt-dlp",
    f5_desc: "เลือกใช้คุกกี้จาก Chrome / Edge / Firefox สำหรับคลิปจำกัดอายุ พร้อมหน้า Settings ตรวจสถานะ FFmpeg และไฟล์ Log",
    f6_title: "โหมดมืด/สว่าง & จำค่าอัตโนมัติ",
    f6_desc: "สลับ Dark Mode / Light Mode ได้ตามชอบ แอปจดจำโฟลเดอร์ปลายทาง รูปแบบ ความละเอียด และขนาดหน้าต่างล่าสุดไว้ให้",
    dl_kicker: "ดาวน์โหลดสำหรับ WINDOWS",
    dl_title: "เลือกรูปแบบที่เหมาะกับคุณ",
    dl_sub: "รองรับ Windows 10 และ Windows 11 (64-bit) — ดาวน์โหลดจาก GitHub Releases อย่างปลอดภัย",
    dl_rec_badge: "แนะนำ (Recommended)",
    dl_inst_title: "Windows Installer",
    dl_inst_desc: "ตัวติดตั้งมาตรฐานเหมือนโปรแกรม Windows ทั่วไป กด Next → Install พร้อมใช้งานได้ทันที",
    dl_inst_1: "สร้างไอคอนบน Desktop และ Start Menu อัตโนมัติ",
    dl_inst_2: "เปิดโปรแกรมรวดเร็ว (ไม่ต้องแตกไฟล์ใหม่ทุกครั้ง)",
    dl_inst_3: "รวม FFmpeg ไว้พร้อมใช้งาน โหลด 4K และ MP3 ได้เลย",
    dl_inst_4: "ถอนการติดตั้งได้สะอาดผ่าน Windows Settings",
    dl_inst_btn: "ดาวน์โหลด DevioFetch_Setup.exe",
    dl_port_badge: "แบบพกพา (Portable)",
    dl_port_title: "Portable Standalone",
    dl_port_desc: "ไฟล์เดียวจบ ไม่ต้องติดตั้ง เหมาะสำหรับพกพาใส่แฟลชไดรฟ์หรือทดลองใช้งานทันที",
    dl_port_1: "ดับเบิลคลิกเปิดใช้งานได้ทันที ไม่ต้องติดตั้ง",
    dl_port_2: "เก็บไฟล์ตั้งค่าและประวัติไว้ข้างตัวโปรแกรม",
    dl_port_3: "ลบไฟล์ทิ้งเมื่อไม่ใช้ ไม่มีค่าค้างในระบบ",
    dl_port_4: "แนะนำติดตั้ง FFmpeg เพิ่มผ่าน <code>winget install Gyan.FFmpeg</code>",
    dl_port_btn: "ดาวน์โหลด DevioFetch_Portable.exe",
    ss_title: "หาก Windows แสดงหน้าต่างสีฟ้า “Windows protected your PC”",
    ss_desc:
      "เป็นเรื่องปกติของโปรแกรมโอเพนซอร์สที่ยังไม่ได้ซื้อใบรับรอง (Code Signing Certificate) ให้คลิกที่ <strong>More info</strong> (ข้อมูลเพิ่มเติม) แล้วกดปุ่ม <strong>Run anyway</strong> (เรียกใช้ต่อไป) เพื่อเปิดโปรแกรมครับ คุณสามารถตรวจสอบซอร์สโค้ดทั้งหมดได้ตลอดเวลาบน GitHub",
    how_kicker: "เริ่มต้นง่ายมาก",
    how_title: "ใช้งานเสร็จใน 3 ขั้นตอน",
    s1_title: "คัดลอกและกด Paste",
    s1_desc: "ก๊อปลิงก์ YouTube, TikTok หรือเพลย์ลิสต์ แล้วกด Paste แอปจะดึงรูปปกและความละเอียดจริงมาให้ทันที",
    s2_title: "เลือก MP4 หรือ MP3",
    s2_desc: "กดสลับโหมดวิดีโอ/เสียง เลือกความละเอียดที่ต้องการ (สูงสุด 4K หรือ 320 kbps) และเลือกโฟลเดอร์ปลายทาง",
    s3_title: "กด Download & เปิดดูทันที",
    s3_desc: "ติดตามความเร็วและเวลาคงเหลือแบบเรียลไทม์ เมื่อเสร็จแล้วกด Play File หรือ Show in Folder ได้เลย",
    faq_title: "คำถามที่พบบ่อย",
    q1: "ทำไมต้องใช้ FFmpeg และต้องติดตั้งเองไหม?",
    a1: "FFmpeg ใช้สำหรับรวมสตรีมภาพ+เสียงความละเอียดสูง (1080p / 2K / 4K) และการแปลงไฟล์เป็น MP3 หากโหลดแบบ <strong>Windows Installer (DevioFetch_Setup.exe)</strong> จะมี FFmpeg พร้อมใช้งานทันที ส่วนแบบ Portable สามารถติดตั้งเพิ่มง่าย ๆ ด้วยคำสั่ง <code>winget install Gyan.FFmpeg</code>",
    q2: "รองรับเว็บไซต์ไหนบ้าง?",
    a2: "ขับเคลื่อนด้วย <strong>yt-dlp</strong> จึงรองรับ YouTube (รวมถึง Shorts และ Playlist), TikTok, Facebook, X (Twitter), Vimeo และเว็บไซต์วิดีโออื่น ๆ อีกหลายร้อยเว็บ",
    q3: "ข้อมูลส่วนตัวหรือลิงก์ที่โหลดถูกส่งไปที่เซิร์ฟเวอร์ไหม?",
    a3: "<strong>ไม่เลยครับ</strong> แอปทำงานบนเครื่องของคุณ 100% ประวัติการดาวน์โหลดและการตั้งค่าถูกเก็บไว้ในเครื่องของคุณเท่านั้น",
  },
  en: {
    nav_features: "Features",
    nav_download: "Download",
    nav_howto: "How It Works",
    nav_faq: "FAQ",
    hero_badge: "Windows 10 / 11 (64-bit) • Free & Open Source",
    hero_title: 'Download <span class="gradient-text">4K Video &amp; MP3</span><br />Fast, Clean, One-Click Simple',
    hero_sub:
      "DevioFetch is a modern Windows desktop app powered by yt-dlp and FFmpeg. Preview real resolutions up to 4K, batch-download YouTube playlists, cancel anytime, and run at full local speed with zero ads.",
    btn_download_installer: "Download Installer (.exe)",
    btn_view_options: "Portable Version",
    meta_free: "100% Free & Open Source",
    meta_noads: "Zero Ads or Tracking",
    meta_speed: "Full Local Speed",
    feat_kicker: "EVERYTHING YOU NEED",
    feat_title: "Built for Speed and Clarity",
    feat_sub: "Runs directly on your PC — no server limits, no quality compression.",
    f1_title: "Real Resolutions up to 4K & 320 kbps MP3",
    f1_desc: "Inspects real video streams (4K / 2K / 1080p 60fps / 720p) with estimated file sizes, or extracts crisp MP3 audio.",
    f2_title: "Playlist & Batch Queue",
    f2_desc: "Load full YouTube playlists or paste multiple links at once, pick individual videos, and download unattended.",
    f3_title: "Instant Cancel & Auto Cleanup",
    f3_desc: "Stop single downloads or active queues anytime with automatic removal of temporary .part and .ytdl files.",
    f4_title: "Searchable History & Instant Play",
    f4_desc: "Track downloads with file sizes, filter MP4/MP3, play files immediately, open Explorer, or reload URLs in one click.",
    f5_title: "Browser Cookies & yt-dlp Updater",
    f5_desc: "Optionally read cookies from Chrome, Edge, or Firefox for login-gated videos, plus built-in FFmpeg checks and logs.",
    f6_title: "Dark / Light Mode & Saved Preferences",
    f6_desc: "Switch themes effortlessly. DevioFetch remembers your save folder, preferred format, quality, and window size.",
    dl_kicker: "DOWNLOAD FOR WINDOWS",
    dl_title: "Choose Your Preferred Edition",
    dl_sub: "Supports Windows 10 & Windows 11 (64-bit) — hosted safely on GitHub Releases.",
    dl_rec_badge: "Recommended",
    dl_inst_title: "Windows Installer",
    dl_inst_desc: "Standard Windows setup wizard. Click Next → Install and start downloading right away.",
    dl_inst_1: "Creates Desktop and Start Menu shortcuts automatically",
    dl_inst_2: "Faster launch speed (no temporary extraction on startup)",
    dl_inst_3: "Includes FFmpeg ready for 4K merging and MP3 conversion",
    dl_inst_4: "Clean uninstall via Windows Settings → Installed Apps",
    dl_inst_btn: "Download DevioFetch_Setup.exe",
    dl_port_badge: "Portable Edition",
    dl_port_title: "Portable Standalone",
    dl_port_desc: "Single executable with zero installation. Great for USB drives or quick testing.",
    dl_port_1: "Double-click to run immediately — no installer required",
    dl_port_2: "Stores settings and history right next to the executable",
    dl_port_3: "Delete the file to remove — leaves zero registry traces",
    dl_port_4: "Optional FFmpeg via <code>winget install Gyan.FFmpeg</code>",
    dl_port_btn: "Download DevioFetch_Portable.exe",
    ss_title: 'If Windows shows “Windows protected your PC”',
    ss_desc:
      "This is normal for indie open-source Windows apps without a paid Code Signing Certificate. Click <strong>More info</strong> and then <strong>Run anyway</strong>. Full source code is publicly verifiable on GitHub.",
    how_kicker: "EFFORTLESS WORKFLOW",
    how_title: "Done in 3 Simple Steps",
    s1_title: "Copy & Click Paste",
    s1_desc: "Copy any YouTube, TikTok, or playlist URL and hit Paste — DevioFetch fetches thumbnail and real resolutions automatically.",
    s2_title: "Pick MP4 or MP3",
    s2_desc: "Toggle between MP4 Video and MP3 Audio in one click, pick your resolution or bitrate, and choose your save folder.",
    s3_title: "Download & Play Instantly",
    s3_desc: "Watch live speed and ETA progress. Once complete, click Play File or Show in Folder right from the card.",
    faq_title: "Frequently Asked Questions",
    q1: "Why is FFmpeg needed, and do I have to install it?",
    a1: "FFmpeg merges high-resolution video + audio streams (1080p / 2K / 4K) and converts audio to MP3. The <strong>Windows Installer</strong> bundles FFmpeg out of the box. For the Portable build, run <code>winget install Gyan.FFmpeg</code> once.",
    q2: "Which sites are supported?",
    a2: "Powered by <strong>yt-dlp</strong>, DevioFetch supports YouTube (including Shorts & Playlists), TikTok, Facebook, X (Twitter), Vimeo, and hundreds of other video platforms.",
    q3: "Are my URLs or history sent to any external server?",
    a3: "<strong>Never.</strong> DevioFetch runs 100% locally on your PC. Your settings and download history stay strictly on your own disk.",
  },
};

function formatMB(bytes) {
  if (!bytes || bytes <= 0) return "";
  return `(${(bytes / (1024 * 1024)).toFixed(1)} MB)`;
}

function applyLanguage(lang) {
  const dict = TRANSLATIONS[lang] || TRANSLATIONS.th;
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key && dict[key]) {
      el.innerHTML = dict[key];
    }
  });
  const btn = document.getElementById("langToggle");
  if (btn) btn.textContent = lang === "th" ? "EN" : "TH";
  localStorage.setItem("deviofetch_lang", lang);
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  const icon = document.getElementById("themeIcon");
  if (icon) icon.textContent = theme === "dark" ? "☀️" : "🌙";
  localStorage.setItem("deviofetch_theme", theme);
}

async function hydrateLatestRelease() {
  const installerBtn = document.getElementById("installerDownloadBtn");
  const portableBtn = document.getElementById("portableDownloadBtn");
  const heroBtn = document.getElementById("heroInstallerBtn");
  const badge = document.getElementById("releaseBadge");
  const instSize = document.getElementById("installerSize");
  const portSize = document.getElementById("portableSize");

  try {
    const res = await fetch(`https://api.github.com/repos/${GITHUB_REPO}/releases/latest`, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) return;
    const data = await res.json();
    const tag = data.tag_name || "";
    const assets = Array.isArray(data.assets) ? data.assets : [];

    const setupAsset = assets.find((a) => /setup.*\.exe$/i.test(a.name));
    const portableAsset = assets.find((a) => /portable.*\.exe$/i.test(a.name) || (/^deviofetch\.exe$/i.test(a.name)));

    if (tag && badge) {
      badge.textContent = `${tag} • Windows 10 / 11 (64-bit) • Open Source`;
    }
    if (setupAsset && installerBtn) {
      installerBtn.href = setupAsset.browser_download_url;
      if (heroBtn) heroBtn.href = setupAsset.browser_download_url;
      if (instSize) instSize.textContent = formatMB(setupAsset.size);
    } else if (installerBtn) {
      installerBtn.href = data.html_url || RELEASES_FALLBACK;
    }

    if (portableAsset && portableBtn) {
      portableBtn.href = portableAsset.browser_download_url;
      if (portSize) portSize.textContent = formatMB(portableAsset.size);
    } else if (portableBtn) {
      portableBtn.href = data.html_url || RELEASES_FALLBACK;
    }
  } catch {
    // Graceful fallback to GitHub Releases page
  }
}

document.addEventListener("DOMContentLoaded", () => {
  // Restore saved language & theme
  const savedTheme = localStorage.getItem("deviofetch_theme") || "dark";
  const savedLang = localStorage.getItem("deviofetch_lang") || "th";
  applyTheme(savedTheme);
  applyLanguage(savedLang);

  document.getElementById("themeToggle")?.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  document.getElementById("langToggle")?.addEventListener("click", () => {
    const cur = document.documentElement.lang || "th";
    applyLanguage(cur === "th" ? "en" : "th");
  });

  // Interactive mockup sidebar tabs
  document.querySelectorAll(".mock-nav").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      document.querySelectorAll(".mock-nav").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".mock-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`panel-${target}`)?.classList.add("active");
    });
  });

  hydrateLatestRelease();
});
