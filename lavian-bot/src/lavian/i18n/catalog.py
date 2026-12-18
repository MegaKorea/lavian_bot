from lavian.i18n.types import Lang

CATALOG: dict[str, dict[Lang, str]] = {
    "welcome": {
        Lang.VI: "Chào anh/chị {full_name}!",
        Lang.EN: "Hello, {full_name}!",
        Lang.ID: "Selamat datang, {full_name}!",
    },
    "welcome.no_name": {
        Lang.VI: "Chào anh/chị!",
        Lang.EN: "Hello!",
        Lang.ID: "Selamat datang!",
    },
    "cmd.setname.desc": {
        Lang.VI: "Đặt hoặc sửa họ tên nhân viên",
        Lang.EN: "Set or correct an employee's full name",
        Lang.ID: "Atur atau perbaiki nama lengkap karyawan",
    },
    "admin.setname.usage": {
        Lang.VI: "Cú pháp: /setname <tg_id>; <Họ tên> (tối đa 128 ký tự)",
        Lang.EN: "Usage: /setname <tg_id>; <Full name> (up to 128 characters)",
        Lang.ID: "Format: /setname <tg_id>; <Nama lengkap> (maksimal 128 karakter)",
    },
    "admin.setname.done": {
        Lang.VI: "Đã cập nhật họ tên của {telegram_id}: {full_name}",
        Lang.EN: "Full name updated for {telegram_id}: {full_name}",
        Lang.ID: "Nama lengkap untuk {telegram_id} telah diperbarui: {full_name}",
    },
    "admin.error.status_pending": {
        Lang.VI: "Tài khoản này chưa được duyệt. Dùng /approve để duyệt.",
        Lang.EN: "This account is pending approval. Use /approve.",
        Lang.ID: "Akun ini belum disetujui. Gunakan /approve.",
    },
    "admin.error.not_found": {
        Lang.VI: "Không tìm thấy tài khoản.",
        Lang.EN: "Account not found.",
        Lang.ID: "Akun tidak ditemukan.",
    },
    "admin.whois.usage": {
        Lang.VI: "Cú pháp: /whois <tg_id>",
        Lang.EN: "Usage: /whois <tg_id>",
        Lang.ID: "Format: /whois <tg_id>",
    },
    "admin.whois.done": {
        Lang.VI: "Họ tên: {name}\nBộ phận: {dept}\nVai trò: {role}\nTrạng thái: {status}",
        Lang.EN: "Full name: {name}\nDepartment: {dept}\nRole: {role}\nStatus: {status}",
        Lang.ID: "Nama lengkap: {name}\nDepartemen: {dept}\nPeran: {role}\nStatus: {status}",
    },
    "cmd.whois.desc": {
        Lang.VI: "Xem hồ sơ nhân viên",
        Lang.EN: "View employee profile",
        Lang.ID: "Lihat profil karyawan",
    },
    "cmd.start.desc": {
        Lang.VI: "Bắt đầu",
        Lang.EN: "Start",
        Lang.ID: "Mulai",
    },
    "cmd.help.desc": {
        Lang.VI: "Xem các lệnh",
        Lang.EN: "Show commands",
        Lang.ID: "Tampilkan perintah",
    },
    "unknown_command": {
        Lang.VI: "Mình không nhận ra lệnh này. Các lệnh có sẵn:",
        Lang.EN: "Unknown command. Available commands:",
        Lang.ID: "Perintah tidak dikenal. Perintah yang tersedia:",
    },
    "help.header": {
        Lang.VI: "Các lệnh có sẵn:",
        Lang.EN: "Available commands:",
        Lang.ID: "Perintah yang tersedia:",
    },
    "blocked": {
        Lang.VI: "Tài khoản đã bị khoá. Vui lòng liên hệ quản trị viên.",
        Lang.EN: "Account blocked. Please contact an administrator.",
        Lang.ID: "Akun diblokir. Silakan hubungi admin.",
    },
    "not_approved": {
        Lang.VI: "Xin chào! Tài khoản của anh/chị đang chờ quản trị viên xác "
        "nhận. Mã của anh/chị: {telegram_id}. Vui lòng gửi mã "
        "này cho quản trị viên.",
        Lang.EN: "Your account is awaiting approval. Send your ID {telegram_id} "
        "to an administrator.",
        Lang.ID: "Akun Anda menunggu persetujuan. Kirim ID Anda {telegram_id} kepada admin.",
    },
}
