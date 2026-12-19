from lavian.i18n.types import Lang

CATALOG: dict[str, dict[Lang, str]] = {
    "unsupported": {
        Lang.VI: "Hiện tại mình chỉ hỗ trợ tin nhắn văn bản.",
        Lang.EN: "I can only process text messages for now.",
        Lang.ID: "Saat ini saya hanya bisa memproses pesan teks.",
    },
    "too_long": {
        Lang.VI: "Tin nhắn quá dài (tối đa {max} ký tự). Anh/chị vui lòng rút gọn hoặc chia nhỏ.",
        Lang.EN: "Your message exceeds {max} characters. Please shorten or split it.",
        Lang.ID: "Pesan Anda melebihi {max} karakter. Silakan persingkat atau bagi pesan.",
    },
    "rate_window.minute": {Lang.VI: "phút", Lang.EN: "minute", Lang.ID: "menit"},
    "rate_window.day": {Lang.VI: "ngày", Lang.EN: "day", Lang.ID: "hari"},
    "rate_limited": {
        Lang.VI: "Anh/chị đã chạm giới hạn {limit} tin/{window}. "
        "Có thể dùng lại lúc {reset_at:%H:%M}.",
        Lang.EN: "You reached the limit of {limit} messages per {window}. "
        "Try again at {reset_at:%H:%M}.",
        Lang.ID: "Anda telah mencapai batas {limit} pesan per {window}. "
        "Silakan coba lagi pukul {reset_at:%H:%M}.",
    },
    "activated": {
        Lang.VI: "Tài khoản đã được kích hoạt, chào anh/chị {full_name}!",
        Lang.EN: "Your account is active. Welcome, {full_name}!",
        Lang.ID: "Akun Anda sudah aktif. Selamat datang, {full_name}!",
    },
    "admin.new_request": {
        Lang.VI: "Yêu cầu truy cập mới: {telegram_id} ({display_name}). "
        "Duyệt: /approve {telegram_id}; Họ tên; Bộ phận; employee",
        Lang.EN: "New access request: {telegram_id} ({display_name}). "
        "Approve: /approve {telegram_id}; Full name; Department; employee",
        Lang.ID: "Permintaan akses baru: {telegram_id} ({display_name}). "
        "Setujui: /approve {telegram_id}; Nama lengkap; "
        "Departemen; employee",
    },
    "admin.error.permission_denied": {
        Lang.VI: "Anh/chị không có quyền thực hiện lệnh này.",
        Lang.EN: "You do not have permission to use this command.",
        Lang.ID: "Anda tidak memiliki izin untuk menggunakan perintah ini.",
    },
    "admin.error.last_admin": {
        Lang.VI: "Phải còn ít nhất một quản trị viên.",
        Lang.EN: "At least one active administrator must remain.",
        Lang.ID: "Harus ada setidaknya satu admin aktif.",
    },
    "admin.error.status_active": {
        Lang.VI: "Tài khoản này đang hoạt động. Dùng /setname, /setrole hoặc "
        "/setdept để đổi hồ sơ.",
        Lang.EN: "This account is active. Use /setname, /setrole or /setdept to edit the profile.",
        Lang.ID: "Akun ini aktif. Gunakan /setname, /setrole atau /setdept untuk mengubah profil.",
    },
    "admin.error.status_blocked": {
        Lang.VI: "Tài khoản này đang bị khoá. Dùng /unblock để mở khoá.",
        Lang.EN: "This account is blocked. Use /unblock to restore access.",
        Lang.ID: "Akun ini diblokir. Gunakan /unblock untuk membuka blokir.",
    },
    "admin.pending.empty": {
        Lang.VI: "Không có tài khoản chờ duyệt.",
        Lang.EN: "No accounts are awaiting approval.",
        Lang.ID: "Tidak ada akun yang menunggu persetujuan.",
    },
    "admin.pending.header": {
        Lang.VI: "Tài khoản chờ duyệt (tối đa {limit}):",
        Lang.EN: "Pending accounts (up to {limit}):",
        Lang.ID: "Akun yang menunggu persetujuan (maksimal {limit}):",
    },
    "admin.pending.row": {
        Lang.VI: "{telegram_id} · {display_name} · {requested_at}",
        Lang.EN: "{telegram_id} · {display_name} · {requested_at}",
        Lang.ID: "{telegram_id} · {display_name} · {requested_at}",
    },
    "admin.approve.done": {
        Lang.VI: "Đã duyệt {telegram_id} · {full_name} · {department} · {role}.",
        Lang.EN: "Approved {telegram_id} · {full_name} · {department} · {role}.",
        Lang.ID: "Disetujui: {telegram_id} · {full_name} · {department} · {role}.",
    },
    "admin.block.done": {
        Lang.VI: "Đã khoá tài khoản {telegram_id}.",
        Lang.EN: "Blocked account {telegram_id}.",
        Lang.ID: "Akun {telegram_id} diblokir.",
    },
    "admin.unblock.done": {
        Lang.VI: "Đã mở khoá tài khoản {telegram_id}.",
        Lang.EN: "Unblocked account {telegram_id}.",
        Lang.ID: "Blokir akun {telegram_id} dibuka.",
    },
    "admin.setrole.done": {
        Lang.VI: "Đã đổi vai trò của {telegram_id} thành {role}.",
        Lang.EN: "Role for {telegram_id} updated to {role}.",
        Lang.ID: "Peran {telegram_id} diubah menjadi {role}.",
    },
    "admin.setdept.done": {
        Lang.VI: "Đã đổi bộ phận của {telegram_id} thành {department}.",
        Lang.EN: "Department for {telegram_id} updated to {department}.",
        Lang.ID: "Departemen {telegram_id} diubah menjadi {department}.",
    },
    "cmd.pending.desc": {
        Lang.VI: "Xem danh sách chờ duyệt",
        Lang.EN: "List pending accounts",
        Lang.ID: "Lihat akun yang menunggu persetujuan",
    },
    "admin.pending.usage": {
        Lang.VI: "Cú pháp: /pending",
        Lang.EN: "Usage: /pending",
        Lang.ID: "Format: /pending",
    },
    "cmd.approve.desc": {
        Lang.VI: "Duyệt nhân viên",
        Lang.EN: "Approve an employee",
        Lang.ID: "Setujui karyawan",
    },
    "admin.approve.usage": {
        Lang.VI: "Cú pháp: /approve <tg_id>; <Họ tên>; <Bộ phận>; <vai trò> "
        "(employee|manager|director|admin)",
        Lang.EN: "Usage: /approve <tg_id>; <Full name>; <Department>; <role> "
        "(employee|manager|director|admin)",
        Lang.ID: "Format: /approve <tg_id>; <Nama lengkap>; <Departemen>; "
        "<peran> (employee|manager|director|admin)",
    },
    "cmd.block.desc": {
        Lang.VI: "Khoá tài khoản",
        Lang.EN: "Block an account",
        Lang.ID: "Blokir akun",
    },
    "admin.block.usage": {
        Lang.VI: "Cú pháp: /block <tg_id>",
        Lang.EN: "Usage: /block <tg_id>",
        Lang.ID: "Format: /block <tg_id>",
    },
    "cmd.unblock.desc": {
        Lang.VI: "Mở khoá tài khoản",
        Lang.EN: "Unblock an account",
        Lang.ID: "Buka blokir akun",
    },
    "admin.unblock.usage": {
        Lang.VI: "Cú pháp: /unblock <tg_id>",
        Lang.EN: "Usage: /unblock <tg_id>",
        Lang.ID: "Format: /unblock <tg_id>",
    },
    "cmd.setrole.desc": {
        Lang.VI: "Đổi vai trò nhân viên",
        Lang.EN: "Change employee role",
        Lang.ID: "Ubah peran karyawan",
    },
    "admin.setrole.usage": {
        Lang.VI: "Cú pháp: /setrole <tg_id> <vai trò> (employee|manager|director|admin)",
        Lang.EN: "Usage: /setrole <tg_id> <role> (employee|manager|director|admin)",
        Lang.ID: "Format: /setrole <tg_id> <peran> (employee|manager|director|admin)",
    },
    "cmd.setdept.desc": {
        Lang.VI: "Đổi bộ phận nhân viên",
        Lang.EN: "Change employee department",
        Lang.ID: "Ubah departemen karyawan",
    },
    "admin.setdept.usage": {
        Lang.VI: "Cú pháp: /setdept <tg_id>; <Bộ phận>",
        Lang.EN: "Usage: /setdept <tg_id>; <Department>",
        Lang.ID: "Format: /setdept <tg_id>; <Departemen>",
    },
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
