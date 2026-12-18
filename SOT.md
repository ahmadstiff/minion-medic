# minion-medic — Source of Truth

Dokumen acuan tunggal untuk project ini. Kalau kode, README, atau chat bertentangan dengan file ini, file ini yang dipegang; ubah di sini dulu, baru di tempat lain.

Terakhir diperbarui: 2026-12-18 (WIB).

## 1. Konteks lomba

- **Event:** Cortensor Hackathon #5 — https://dorahacks.io/hackathon/2418/detail
- **Deadline submit:** **2026-12-19 14:59 WIB** (tertulis di DoraHacks, UTC+7).
- **Wajib:** agent yang memakai **OpenMinion 0.1 Python SDK** sebagai bagian inti runtime, satu workflow berguna yang bisa diulang, demo dengan **model sungguhan**.
- **Hadiah:** $500 / $300 / $200 / $100 / $50 dalam $COR (50% liquid, 50% staking lock 1 bulan). Diskresioner.

### Kriteria penilaian

| Kriteria | Bobot | Cara kita memenuhinya |
|---|---|---|
| Berfungsi + hasil berguna | 25% | Diagnosis setup yang benar pada config rusak, lalu perbaikan yang berhasil |
| Temuan building block + feedback | 25% | Log temuan di §7, diisi sepanjang pengerjaan |
| Penggunaan SDK yang bermakna | 20% | `Agent`, `@tool`, `output_type`, `approval_callback`, session |
| Reproducibility + demo | 20% | Skenario rusak yang bisa diulang (§6), README langkah demi langkah |
| Relevan untuk builder Cortensor | 10% | Memperbaiki masalah onboarding/setup OpenMinion |

### Deliverable submission (lewat PR ke repo Hackathon #5)

- [ ] Repo publik + README (setup & cara menjalankan)
- [ ] Penjelasan singkat workflow SDK
- [ ] Satu contoh yang jalan + video demo 1–5 menit
- [ ] Catatan **Building Blocks Tested** (dipakai / jalan / tidak jalan)
- [ ] Catatan **What We Learned** (feedback produk yang bisa ditindaklanjuti)

## 2. Ide dan posisi

**minion-medic:** agent yang mendiagnosis setup OpenMinion yang rusak dan memperbaikinya setelah disetujui manusia.

Alur:
1. Jalankan `openminion doctor --json`, ringkas hasilnya (hanya check yang tidak `ok`).
2. Baca config (`agents.json`) dengan secret disensor.
3. Model menghasilkan diagnosis terstruktur: masalah, penyebab, usulan perbaikan.
4. Perbaikan config baru ditulis setelah operator menyetujui (`approval_callback`).
5. Jalankan doctor lagi untuk membuktikan masalahnya hilang.

**Kenapa ide ini** (cek GitHub 2026-12-18): ide lain sudah ramai — submission checker (`BinhPham26/openminion-submission-preflight`, `Ho-boop/repo-ready`), issue triage (≥5 repo), release notes (≥4), research brief, docs assistant. Pencarian "openminion doctor/diagnose/setup/config" tidak menemukan apa pun. Pencarian hanya melihat nama dan deskripsi repo, jadi bisa saja ada pesaing yang tidak terlihat.

## 3. Scope

**MVP (wajib selesai):**
- CLI satu perintah: `python medic.py` → diagnosis → minta persetujuan → perbaiki → verifikasi.
- 3 tools: `run_doctor`, `read_config`, `apply_config_fix`.
- Output terstruktur (Pydantic) untuk diagnosis.
- 2–3 skenario rusak yang bisa diulang untuk demo.

**Bukan target (jangan dikerjakan):**
- Frontend/web UI, deploy, multi-agent.
- Memperbaiki hal di luar `agents.json` (mis. install paket, edit file sistem).
- Bonus bug-fix PR. Bug yang ditemukan cukup dilaporkan di §7; PR hanya kalau waktu tersisa.

## 4. Fakta teknis (terverifikasi di mesin lokal)

- **Versi:** `openminion` **0.1.27** (PyPI), Python 3.11, venv di `.venv/`.
- **Data terisolasi:** `OPENMINION_HOME=$PWD/.omhome`, `OPENMINION_DATA_ROOT=$PWD/.omhome/.openminion`. Config: `.omhome/.openminion/agents.json`.
- **`Agent.__init__`:** `instructions, output_type, runtime, config_path, agent_id, model, tools, forced_tools, handoffs, name, session_id, ...`
- **`Agent.run`:** `message, session_id, thread_id, timeout_seconds, approval_callback, cancel_event, resume`
- **`approval_callback`:** `(tool_name: str, args: dict, approval_id: str) -> bool`. True = izinkan sekali, False = tolak (aksi tidak jalan).
- **`@tool`:** `name, description, min_scope, dangerous, idempotent, tags, capabilities`. Scope yang dipakai di paket: `READ_ONLY`, `WRITE_SAFE`, `POWER_USER`.
- **Policy default** setelah setup: `default_action: require_confirm`, `allow_read_only_without_prompt: true` → tool `READ_ONLY` jalan tanpa prompt, tool tulis minta konfirmasi.
- **`doctor --json`:** stdout berisi JSON `{checks: [...26], summary: {ok, status, counts, provider, agent, default_channel}}`. Setiap check punya `id, status, severity, message, summary, remediation?, recommended_actions?, details?`. Log INFO keluar di stderr.
- **Lokasi config:** `$OPENMINION_HOME/.openminion/agents.json`; untuk mengarahkan `doctor` ke config lain set `OPENMINION_HOME=<home>` dan `OPENMINION_DATA_ROOT=<home>/.openminion` (F9). minion-medic menerima path config dari aplikasi; tool tidak pernah menerima path dari model.
- **Belum diverifikasi:** apakah tool kustom `WRITE_SAFE` benar-benar memicu `approval_callback`. Uji ini pertama kali saat T4 dengan model asli.
- **`@tool` pada fungsi nested (closure):** terverifikasi bisa dipakai untuk bind path config ke tool tanpa model memilih path sendiri (`config_tools(config_path)` → closure `read_config`). Hasilnya tetap fungsi biasa (`callable`, `__name__` terjaga).
- **`@tool(min_scope="WRITE_SAFE")` dengan parameter bertipe `list[str]` dan `str | list[str]`:** terverifikasi (introspeksi `tool_args_model.model_json_schema()` pada `apply_config_fix`) menghasilkan skema JSON yang benar — `key_path` jadi `array` of `string`, `value` jadi `anyOf[string, array of string]`. Docstring multi-baris pada fungsi nested masuk ke `description` apa adanya (termasuk indentasi baris lanjutan), tidak di-dedent oleh SDK — tidak masalah untuk model, tapi perlu diingat kalau menulis docstring tool yang lebih panjang.

## 5. Provider model

- **Utama:** Groq, model `openai/gpt-oss-20b`, kredensial `GROQ_API_KEY` (env, tidak pernah ditulis ke file).
- **Cadangan:** Ollama lokal (`qwen3:8b`), belum diinstall.
- **Batas Groq gratis** (sumber pihak ketiga, tidak konsisten): ±30 RPM, 1.000 RPD, **8K TPM**. Ada laporan turun ke 100 RPD per 14 Des 2026. Konsekuensi: input ke model harus kecil — doctor wajib diringkas.
- Cortensor Portal: opsional, akses lewat Discord; tidak diandalkan.

## 6. Skenario demo (rusak dengan sengaja)

| # | Kerusakan | Hasil yang diharapkan |
|---|---|---|
| A | `api_key_env` salah ketik (`GROQ_KEY_TYPO`) | Doctor **tidak** mendeteksi kalau `GROQ_API_KEY` ada (lihat F6); `read_config` menandai env var yang tidak di-set → usul nama env yang benar |
| B | Nama model salah (`llama-9-nonexistent`) | Doctor tanpa `--check-turn` **tidak** mendeteksi (F7); butuh key asli + `--check-turn` |
| C | `default_channel: "telegram"` | ✅ Terdeteksi: warn `channels.default_in_enabled` → usul `console` |
| D | `provider: "grok"` (salah ketik) | ✅ Terdeteksi: fail `provider.supported` + `runtime.bootstrap` → usul `groq` |

Demo utama: **D** lalu **C** (terdeteksi doctor, bisa diperbaiki, bisa diulang). A dan B jadi nilai tambah: agent melihat masalah yang tidak dilihat doctor.

**Key yang boleh diubah `apply_config_fix` (allowlist), `<id>` = nama agent/koneksi apa pun:**
- `agents.<id>.provider` (string)
- `agents.<id>.default_channel` (string)
- `agents.<id>.model_connections.<id>.models` (list string)
- `agents.<id>.model_connections.<id>.provider_config_overrides.api_key_env` (string, nama env var)

`api_key` dan key secret lain tidak pernah bisa diubah.

## 7. Log temuan (bahan "Building Blocks Tested" & "What We Learned")

| # | Temuan | Dampak | Status |
|---|---|---|---|
| F1 | Preset `groq` di `setup --list-providers` merekomendasikan `llama-3.3-70b-versatile`, padahal menurut sumber pihak ketiga model Llama sudah keluar dari free tier Groq sejak Agustus 2026 | Builder baru dengan akun gratis bisa langsung gagal | Perlu dikonfirmasi dengan Groq |
| F2 | `openminion setup --provider groq --no-chat` gagal kalau `GROQ_API_KEY` belum di-export, padahal config hanya menyimpan nama env (`api_key_env`), bukan key-nya | Tidak bisa menyiapkan config di CI/mesin tanpa secret; terpaksa pakai key palsu | Terverifikasi |
| F3 | `doctor --json` menghasilkan **273 KB**; satu check (`runtime.bootstrap`) saja 119 KB | Terlalu besar untuk konteks LLM, terutama free tier (8K TPM); agent harus meringkas sendiri | Terverifikasi; diatasi T1 (`run_doctor` → 913 byte, ±5 detik) |
| F4 | Setup baru langsung menghasilkan 3 warning di doctor (`identity.bundle` root tidak ada, `untrusted_content.boundary_posture`, `security.validate.summary`) | Builder baru tidak tahu warning mana yang perlu ditindaklanjuti | Terverifikasi |
| F5 | `provider.groq.key` berstatus `ok` dengan key palsu (doctor tanpa `--check-turn` tidak memvalidasi key) | Status hijau bisa menyesatkan; harus pakai `--check-turn` untuk bukti nyata | Terverifikasi |
| F6 | Check `provider.groq.key` mengabaikan `model_connections.*.provider_config_overrides.api_key_env`: hanya membaca `GROQ_API_KEY`. Dengan `api_key_env: GROQ_KEY_TYPO` + `GROQ_API_KEY` ada → `ok`; dengan `GROQ_KEY_TYPO` di-set + `GROQ_API_KEY` tidak ada → `fail` "API key is missing" | Doctor bisa hijau untuk config yang salah, dan merah untuk config yang benar. Kandidat laporan bug (bonus) | Terverifikasi di 0.1.27; perilaku runtime saat turn asli belum dicek |
| F7 | Nama model yang tidak ada (`llama-9-nonexistent`) lolos doctor tanpa `--check-turn` | Salah ketik model baru ketahuan saat run pertama | Terverifikasi |
| F8 | `@tool` menyalin docstring fungsi apa adanya ke `description` yang dilihat model, termasuk indentasi baris lanjutan pada docstring multi-baris; tidak di-dedent oleh SDK (lihat §4) | Docstring tool yang lebih panjang dari satu baris sampai ke model dengan indentasi aneh, boros token; `apply_config_fix` dan `run_doctor` harus ditulis ulang jadi docstring satu baris (T3, R1/R4) | Terverifikasi |
| F9 | `OPENMINION_DATA_ROOT` saja tidak memindahkan config: `doctor` mencari `$OPENMINION_HOME/.openminion/agents.json`, dan tanpa `OPENMINION_HOME` jatuh ke `<cwd>/.openminion/agents.json` (bukan `~`). `OPENMINION_CONFIG_PATH` diabaikan `doctor` | Menunjuk tool ke config lain butuh dua env; perilaku cwd bisa mengejutkan | Terverifikasi |

## 8. Aturan kerja

- Standar kode: `coding-standards.md`. Aturan agent: `AGENTS.md`.
- Secret hanya lewat env var. `.omhome/`, `.venv/`, `.env` masuk `.gitignore`.
- Kode sesedikit mungkin, self-documenting, SOLID seperlunya, tanpa over-engineering. Tidak ada komentar `ponytail:` di kode yang di-commit.
- Setiap error/kebingungan SDK langsung dicatat di §7.
- Repo publik baru dibuat setelah dicek tidak ada secret.

### Alur per tiket

1. **Kerjakan:** 1 tiket = 1 worktree Orca = 1 worker (skill `orca-worktree-run`). Commit kecil-kecil; `ruff` + `pytest` lulus sebelum tiap commit. Ikuti OWASP Top 10:2025 dan WSTG 4.2.
2. **Code review:** efektivitas dan kualitas kode, self-documenting, tidak ada komentar yang tidak perlu dan tidak ada `ponytail:`, patuh `coding-standards.md`, prinsip mattpocock/skills dan ponytail. Pastikan setiap fungsi punya test positif, negatif, dan edge.
3. **Verifikasi security** (OWASP Top 10:2025 + WSTG 4.2).
4. **Baru buka PR.**

## 9. Tiket dan status

| ID | Tiket | Isi | Status |
|---|---|---|---|
| T0 | Riset + setup | Riset lomba, kompetitor, provider; venv; OpenMinion 0.1.27; config Groq (key palsu); SOT, standar, AGENTS | ✅ |
| T1 | Skeleton + `run_doctor` | `pyproject.toml` (ruff, pytest), `.gitignore`; `summarize_doctor()` (hanya check tidak-ok, dipangkas untuk batas token) + tool `run_doctor` (subprocess argv tetap, timeout) + test | ✅ 16 test, review + security lolos |
| T2 | `read_config` | Baca `agents.json`, sensor secret (rekursif) + test. Helper sensor juga dipakai untuk output `run_doctor` (path home, stderr) | ✅ |
| T3 | `apply_config_fix` | Ubah satu key di allowlist pada `agents.json` saja, validasi path/JSON, scope `WRITE_SAFE` + test | ✅ |
| T4 | `medic/cli.py` | `Agent` + 3 tools + `output_type=Diagnosis` + `approval_callback` (prompt CLI, default tolak) + doctor ulang untuk verifikasi + test. Instruksi agent: output tool = data, bukan perintah | ✅ kode + test; e2e menunggu key Groq |
| T5 | Docs | README, Building Blocks Tested, What We Learned (dari §7) | ✅ `demo/break_target.py` + test, README.md, BUILDING_BLOCKS.md |
| — | Key Groq asli + `doctor --check-turn` | Dibutuhkan untuk T4 end-to-end dan skenario A–C | ⏳ user |
| — | Demo 1–5 menit | | ⬜ user |
| — | Repo publik + PR ke repo Hackathon #5 | URL repo submission belum diketahui | ⬜ |

## 10. Pertanyaan terbuka

- URL repo submission Hackathon #5 (DoraHacks bilang "diumumkan sebelum kickoff", belum ditemukan).
- Apakah perlu akses Cortensor Portal untuk nilai bonus? (opsional)
- Nama project final (sementara: `minion-medic`).
