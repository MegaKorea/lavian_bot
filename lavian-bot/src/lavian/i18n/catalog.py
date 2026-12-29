"""Every fixed message in three languages (ADR-007). Vietnamese is the source text."""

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
        Lang.ID: "Pesan Anda melebihi {max} karakter. Silakan persingkat atau bagi menjadi "
        "beberapa pesan.",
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
        Lang.EN: "Hello! Your account is awaiting approval. Your ID: {telegram_id}. "
        "Please send this ID to an administrator.",
        Lang.ID: "Halo! Akun Anda sedang menunggu persetujuan admin. ID Anda: {telegram_id}. "
        "Silakan kirim ID ini kepada admin.",
    },
    "ai_busy": {
        Lang.VI: "Xin lỗi, trợ lý đang bận, anh/chị thử lại sau ít phút.",
        Lang.EN: "Sorry, the assistant is busy. Please try again in a few minutes.",
        Lang.ID: "Maaf, asisten sedang sibuk. Silakan coba lagi beberapa menit lagi.",
    },
    "busy_previous": {
        Lang.VI: "Mình đang trả lời tin trước của anh/chị. Anh/chị gửi lại tin này sau khi nhận "
        "được câu trả lời nhé.",
        Lang.EN: "I am still answering your previous message. Please send this one again after "
        "you receive the answer.",
        Lang.ID: "Saya masih menjawab pesan Anda sebelumnya. Silakan kirim ulang pesan ini "
        "setelah Anda menerima jawabannya.",
    },
    "dont_remember_ack": {
        Lang.VI: "(Mình sẽ không ghi nhớ thông tin này.)",
        Lang.EN: "(I will not remember this information.)",
        Lang.ID: "(Saya tidak akan mengingat informasi ini.)",
    },
    "dont_remember_retry": {
        Lang.VI: "(Mình sẽ không ghi nhớ tin này, nhưng hiện chưa xoá được thông tin ở tin trước "
        "nếu nó đã được ghi nhớ. Anh/chị vui lòng mở /memory sau ít phút để tự xoá mục "
        "đó.)",
        Lang.EN: "(I will not remember this message, but I could not delete the information from "
        "the previous message if it was already saved. Please open /memory in a few "
        "minutes to delete that item yourself.)",
        Lang.ID: "(Saya tidak akan mengingat pesan ini, tetapi informasi dari pesan sebelumnya "
        "belum dapat dihapus jika sudah tersimpan. Silakan buka /memory beberapa menit "
        "lagi untuk menghapus sendiri item tersebut.)",
    },
    "memory_busy": {
        Lang.VI: "Bộ nhớ đang được cập nhật nên chưa có gì bị xoá. Anh/chị vui lòng thử lại sau "
        "ít phút.",
        Lang.EN: "The memory is being updated, so nothing has been deleted yet. Please try again "
        "in a few minutes.",
        Lang.ID: "Memori sedang diperbarui, jadi belum ada yang dihapus. Silakan coba lagi "
        "beberapa menit lagi.",
    },
    "guard.refusal": {
        Lang.VI: "Xin lỗi, mình không thể hỗ trợ yêu cầu này. Anh/chị cần mình giúp việc gì khác "
        "không?",
        Lang.EN: "Sorry, I cannot help with this request. Is there anything else I can do for you?",
        Lang.ID: "Maaf, saya tidak dapat memenuhi permintaan ini. Apakah ada hal lain yang bisa "
        "saya bantu?",
    },
    "new.done": {
        Lang.VI: "Đã bắt đầu cuộc trò chuyện mới.",
        Lang.EN: "Started a new conversation.",
        Lang.ID: "Percakapan baru telah dimulai.",
    },
    "cmd.new.desc": {
        Lang.VI: "Bắt đầu cuộc trò chuyện mới",
        Lang.EN: "Start a new conversation",
        Lang.ID: "Mulai percakapan baru",
    },
    "cmd.docs.desc": {
        Lang.VI: "Xem tài liệu công ty",
        Lang.EN: "View company documents",
        Lang.ID: "Lihat dokumen perusahaan",
    },
    "cmd.memory.desc": {
        Lang.VI: "Xem và xoá những điều đã ghi nhớ",
        Lang.EN: "View and delete remembered items",
        Lang.ID: "Lihat dan hapus hal yang diingat",
    },
    "cmd.forget.desc": {
        Lang.VI: "Xoá toàn bộ ghi nhớ",
        Lang.EN: "Delete all remembered items",
        Lang.ID: "Hapus semua memori tentang Anda",
    },
    "cmd.lang.desc": {
        Lang.VI: "Chọn ngôn ngữ hiển thị",
        Lang.EN: "Choose the display language",
        Lang.ID: "Pilih bahasa tampilan",
    },
    "lang.prompt": {
        Lang.VI: "Chọn ngôn ngữ hiển thị:",
        Lang.EN: "Choose the display language:",
        Lang.ID: "Pilih bahasa tampilan:",
    },
    "lang.set": {
        Lang.VI: "Đã chuyển sang tiếng Việt.",
        Lang.EN: "Switched to English.",
        Lang.ID: "Bahasa telah diubah ke Bahasa Indonesia.",
    },
    "memory.empty": {
        Lang.VI: "Mình chưa ghi nhớ gì về anh/chị.",
        Lang.EN: "I have not remembered anything about you yet.",
        Lang.ID: "Saya belum mengingat apa pun tentang Anda.",
    },
    "memory.header": {
        Lang.VI: "Những điều mình đang nhớ về anh/chị:",
        Lang.EN: "What I remember about you:",
        Lang.ID: "Hal-hal yang saya ingat tentang Anda:",
    },
    "memory.btn_delete": {
        Lang.VI: "Xoá",
        Lang.EN: "Delete",
        Lang.ID: "Hapus",
    },
    "memory.btn_delete_all": {
        Lang.VI: "Xoá tất cả",
        Lang.EN: "Delete all",
        Lang.ID: "Hapus semua",
    },
    "memory.btn_prev": {
        Lang.VI: "◀ Trước",
        Lang.EN: "◀ Previous",
        Lang.ID: "◀ Sebelumnya",
    },
    "memory.btn_next": {
        Lang.VI: "Sau ▶",
        Lang.EN: "Next ▶",
        Lang.ID: "Berikutnya ▶",
    },
    "memory.item_gone": {
        Lang.VI: "Mục này không còn tồn tại. Đã bắt đầu cuộc trò chuyện mới.",
        Lang.EN: "This item no longer exists. Started a new conversation.",
        Lang.ID: "Item ini sudah tidak ada. Percakapan baru telah dimulai.",
    },
    "memory.deleted_session_reset": {
        Lang.VI: "Đã xoá mục này và bắt đầu cuộc trò chuyện mới.",
        Lang.EN: "Deleted this item and started a new conversation.",
        Lang.ID: "Item ini telah dihapus dan percakapan baru telah dimulai.",
    },
    "forget.confirm": {
        Lang.VI: "Xoá toàn bộ ghi nhớ về anh/chị?",
        Lang.EN: "Delete everything I remember about you?",
        Lang.ID: "Hapus semua memori tentang Anda?",
    },
    "forget.btn_yes": {
        Lang.VI: "Có",
        Lang.EN: "Yes",
        Lang.ID: "Ya",
    },
    "forget.btn_no": {
        Lang.VI: "Không",
        Lang.EN: "No",
        Lang.ID: "Tidak",
    },
    "forget.done": {
        Lang.VI: "Đã xoá toàn bộ ghi nhớ.",
        Lang.EN: "Deleted everything I remembered.",
        Lang.ID: "Semua memori tentang Anda telah dihapus.",
    },
    "forget.cancelled": {
        Lang.VI: "Đã huỷ, không xoá gì.",
        Lang.EN: "Cancelled. Nothing was deleted.",
        Lang.ID: "Dibatalkan. Tidak ada yang dihapus.",
    },
    "forget.expired": {
        Lang.VI: "Yêu cầu đã hết hạn, không xoá gì.",
        Lang.EN: "The request has expired. Nothing was deleted.",
        Lang.ID: "Permintaan sudah kedaluwarsa. Tidak ada yang dihapus.",
    },
    "forget.unfinished": {
        Lang.VI: "Có thể việc xoá chưa hoàn tất. Anh/chị gửi /forget để xoá lại.",
        Lang.EN: "The deletion may be incomplete. Please send /forget to delete again.",
        Lang.ID: "Penghapusan mungkin belum selesai. Silakan kirim /forget untuk menghapus lagi.",
    },
    "documents.not_found": {
        Lang.VI: "Mình không tìm thấy thông tin này trong tài liệu anh/chị được xem. "
        "Anh/chị nên hỏi quản lý trực tiếp.",
        Lang.EN: "I could not find this information in the documents you can access. "
        "Please ask your manager.",
        Lang.ID: "Saya tidak menemukan informasi ini dalam dokumen yang dapat Anda akses. "
        "Silakan tanyakan kepada atasan Anda.",
    },
    # English names the month: 03/11 is a day in November for some readers and in March for others.
    "documents.label_date": {
        Lang.VI: "{title} (nạp ngày {date:%d/%m/%Y})",
        Lang.EN: "{title} (uploaded {date:%d %b %Y})",
        Lang.ID: "{title} (diunggah {date:%d/%m/%Y})",
    },
    "documents.label_copy": {
        Lang.VI: "{title} (nạp ngày {date:%d/%m/%Y}, bản {number})",
        Lang.EN: "{title} (uploaded {date:%d %b %Y}, copy {number})",
        Lang.ID: "{title} (diunggah {date:%d/%m/%Y}, salinan {number})",
    },
    "documents.same_name": {
        Lang.VI: "Đã có tài liệu “{title}”. Thay bản nào hay thêm mới?",
        Lang.EN: "“{title}” already exists. Replace a copy or add a new one?",
        Lang.ID: "“{title}” sudah ada. Salinan mana yang ingin diganti, atau tambahkan yang baru?",
    },
    "documents.scope": {
        Lang.VI: "Ai được xem “{title}”?",
        Lang.EN: "Who can read “{title}”?",
        Lang.ID: "Siapa yang boleh membaca “{title}”?",
    },
    "documents.pick_departments": {
        Lang.VI: "Chọn một hoặc nhiều bộ phận được xem “{title}”.",
        Lang.EN: "Select one or more departments for “{title}”.",
        Lang.ID: "Pilih satu atau beberapa departemen untuk “{title}”.",
    },
    "documents.pick_roles": {
        Lang.VI: "Chọn một hoặc nhiều vai trò được xem “{title}”.",
        Lang.EN: "Select one or more roles for “{title}”.",
        Lang.ID: "Pilih satu atau beberapa peran untuk “{title}”.",
    },
    "documents.confirm": {
        Lang.VI: "Nạp “{title}” cho {scope}? Nội dung sẽ được gửi tới nhà cung cấp AI.",
        Lang.EN: "Upload “{title}” for {scope}? The content will be sent to the AI provider.",
        Lang.ID: "Unggah “{title}” untuk {scope}? Isinya akan dikirim ke penyedia AI.",
    },
    "documents.confirm_change": {
        Lang.VI: "Đổi quyền xem “{title}” thành {scope}?",
        Lang.EN: "Change access to “{title}” to {scope}?",
        Lang.ID: "Ubah akses “{title}” menjadi {scope}?",
    },
    "documents.expired": {
        Lang.VI: "Đã hết hạn. Hãy gửi lại file hoặc mở lại /docs.",
        Lang.EN: "This session expired. Resend the file or reopen /docs.",
        Lang.ID: "Sesi berakhir. Kirim ulang file atau buka kembali /docs.",
    },
    "documents.btn_replace": {
        Lang.VI: "Thay #{number} · {day} · {scope}",
        Lang.EN: "Replace #{number} · {day} · {scope}",
        Lang.ID: "Ganti #{number} · {day} · {scope}",
    },
    "documents.btn_add": {
        Lang.VI: "Thêm mới",
        Lang.EN: "Add new",
        Lang.ID: "Tambah baru",
    },
    "documents.scope_departments": {
        Lang.VI: "Theo bộ phận",
        Lang.EN: "By department",
        Lang.ID: "Berdasarkan departemen",
    },
    "documents.scope_roles": {
        Lang.VI: "Theo vai trò",
        Lang.EN: "By role",
        Lang.ID: "Berdasarkan peran",
    },
    "documents.btn_done": {
        Lang.VI: "Xong",
        Lang.EN: "Done",
        Lang.ID: "Selesai",
    },
    "documents.btn_upload": {
        Lang.VI: "Nạp",
        Lang.EN: "Upload",
        Lang.ID: "Unggah",
    },
    "documents.btn_save": {
        Lang.VI: "Lưu",
        Lang.EN: "Save",
        Lang.ID: "Simpan",
    },
    "documents.btn_cancel": {
        Lang.VI: "Huỷ",
        Lang.EN: "Cancel",
        Lang.ID: "Batal",
    },
    "documents.processing": {
        Lang.VI: "Đang xử lý…",
        Lang.EN: "Processing…",
        Lang.ID: "Sedang diproses…",
    },
    "documents.waiting": {
        Lang.VI: "Tài liệu cùng tên đang được xử lý. Vui lòng chờ.",
        Lang.EN: "A file with this name is being processed. Please wait.",
        Lang.ID: "Dokumen bernama sama sedang diproses. Mohon tunggu.",
    },
    "documents.cancelled": {
        Lang.VI: "Đã huỷ.",
        Lang.EN: "Cancelled.",
        Lang.ID: "Dibatalkan.",
    },
    "documents.limit": {
        Lang.VI: "Đã đủ {limit} tài liệu. Xoá bớt ở /docs rồi bấm lại.",
        Lang.EN: "Limit of {limit} documents reached. Delete some in /docs and retry.",
        Lang.ID: "Batas {limit} dokumen tercapai. Hapus beberapa di /docs lalu coba lagi.",
    },
    "documents.gone_upload": {
        Lang.VI: "Bản cần thay không còn. Hãy gửi lại file.",
        Lang.EN: "The original is gone. Resend the file.",
        Lang.ID: "Versi lama sudah tidak ada. Kirim ulang file.",
    },
    "documents.pending_upload": {
        Lang.VI: "Đã có bản thay đang xử lý. Hãy gửi lại file sau.",
        Lang.EN: "A replacement is in progress. Resend the file later.",
        Lang.ID: "Versi pengganti sedang diproses. Kirim ulang file nanti.",
    },
    "documents.retry_closed": {
        Lang.VI: "Không thể thử lại. Hãy gửi lại file.",
        Lang.EN: "Retry unavailable. Resend the file.",
        Lang.ID: "Tidak dapat mencoba lagi. Kirim ulang file.",
    },
    "documents.already_ready": {
        Lang.VI: "Tài liệu đã dùng được.",
        Lang.EN: "The document is ready.",
        Lang.ID: "Dokumen sudah siap.",
    },
    "documents.empty": {
        Lang.VI: "Chưa có tài liệu để xem.",
        Lang.EN: "No documents to view yet.",
        Lang.ID: "Belum ada dokumen untuk dilihat.",
    },
    "documents.status_ready": {
        Lang.VI: "Dùng được",
        Lang.EN: "Ready",
        Lang.ID: "Siap",
    },
    "documents.status_processing": {
        Lang.VI: "Đang xử lý",
        Lang.EN: "Processing",
        Lang.ID: "Diproses",
    },
    "documents.status_failed": {
        Lang.VI: "Lỗi",
        Lang.EN: "Failed",
        Lang.ID: "Gagal",
    },
    "documents.replaces": {
        Lang.VI: "Thay #{number}",
        Lang.EN: "Replaces #{number}",
        Lang.ID: "Menggantikan #{number}",
    },
    "documents.departments_count": {
        Lang.VI: "{count} bộ phận",
        Lang.EN: "{count} departments",
        Lang.ID: "{count} departemen",
    },
    "documents.btn_scope": {
        Lang.VI: "Đổi phạm vi",
        Lang.EN: "Change access",
        Lang.ID: "Ubah akses",
    },
    "documents.scope_saved": {
        Lang.VI: "Đã đổi phạm vi xem.",
        Lang.EN: "Access updated.",
        Lang.ID: "Akses diperbarui.",
    },
    "documents.gone": {
        Lang.VI: "Tài liệu không còn, có thể vừa được thay. Hãy mở lại /docs.",
        Lang.EN: "Document gone or replaced. Reopen /docs.",
        Lang.ID: "Dokumen sudah dihapus atau diganti. Buka kembali /docs.",
    },
    "documents.ask_delete": {
        Lang.VI: "Xoá #{number} · {title}?",
        Lang.EN: "Delete #{number} · {title}?",
        Lang.ID: "Hapus #{number} · {title}?",
    },
    "documents.also_delete": {
        Lang.VI: "Bản thay đang chờ cũng sẽ bị xoá.",
        Lang.EN: "The pending replacement will also be deleted.",
        Lang.ID: "Versi pengganti yang tertunda juga akan dihapus.",
    },
    "documents.deleted": {
        Lang.VI: "Đã xoá tài liệu.",
        Lang.EN: "Document deleted.",
        Lang.ID: "Dokumen dihapus.",
    },
    "documents.also_deleted": {
        Lang.VI: "Đã xoá cả bản thay đang chờ.",
        Lang.EN: "The pending replacement was also deleted.",
        Lang.ID: "Versi pengganti yang tertunda juga dihapus.",
    },
    "documents.remove_message": {
        Lang.VI: "Hãy tự xoá tin nhắn chứa file trong cuộc trò chuyện.",
        Lang.EN: "Please delete the message containing the file from the chat.",
        Lang.ID: "Hapus juga pesan berisi file dari percakapan.",
    },
    "documents.btn_back": {
        Lang.VI: "Quay lại",
        Lang.EN: "Back",
        Lang.ID: "Kembali",
    },
    "documents.btn_retry": {
        Lang.VI: "Thử lại",
        Lang.EN: "Try again",
        Lang.ID: "Coba lagi",
    },
    "documents.scope_company": {
        Lang.VI: "Toàn công ty",
        Lang.EN: "Whole company",
        Lang.ID: "Seluruh perusahaan",
    },
    "documents.role_employee": {
        Lang.VI: "Nhân viên",
        Lang.EN: "Employees",
        Lang.ID: "Karyawan",
    },
    "documents.role_manager": {
        Lang.VI: "Quản lý",
        Lang.EN: "Managers",
        Lang.ID: "Manajer",
    },
    "documents.role_director": {
        Lang.VI: "Giám đốc",
        Lang.EN: "Directors",
        Lang.ID: "Direktur",
    },
    "documents.page": {
        Lang.VI: "{count} trang",
        Lang.EN: "{count} page",
        Lang.ID: "{count} halaman",
    },
    "documents.pages": {
        Lang.VI: "{count} trang",
        Lang.EN: "{count} pages",
        Lang.ID: "{count} halaman",
    },
    "documents.sheet": {
        Lang.VI: "{count} sheet",
        Lang.EN: "{count} sheet",
        Lang.ID: "{count} sheet",
    },
    "documents.sheets": {
        Lang.VI: "{count} sheet",
        Lang.EN: "{count} sheets",
        Lang.ID: "{count} sheet",
    },
    "documents.section": {
        Lang.VI: "{count} mục",
        Lang.EN: "{count} section",
        Lang.ID: "{count} bagian",
    },
    "documents.sections": {
        Lang.VI: "{count} mục",
        Lang.EN: "{count} sections",
        Lang.ID: "{count} bagian",
    },
    "documents.ready": {
        Lang.VI: "Đã dùng được: {details}.",
        Lang.EN: "Ready to use: {details}.",
        Lang.ID: "Siap digunakan: {details}.",
    },
    "documents.image_pages": {
        Lang.VI: "Các trang chỉ có ảnh nên mình không đọc được: {pages}.",
        Lang.EN: "Pages that contain only images, which I could not read: {pages}.",
        Lang.ID: "Halaman yang hanya berisi gambar sehingga tidak dapat saya baca: {pages}.",
    },
    "documents.failed": {
        Lang.VI: "Không nạp được: {title}\n{reason}",
        Lang.EN: "Could not add: {title}\n{reason}",
        Lang.ID: "Gagal menambahkan: {title}\n{reason}",
    },
    "documents.old_version_kept": {
        Lang.VI: "Bản cũ vẫn đang được dùng.",
        Lang.EN: "The old version is still in use.",
        Lang.ID: "Versi lama masih digunakan.",
    },
    # One for every `RejectReason`. Most of them cover more than one case.
    "documents.reason.wrong_format": {
        Lang.VI: "Định dạng không được hỗ trợ, hoặc nội dung file không khớp với đuôi tên file. "
        "Mình đọc được file PDF, DOCX, XLSX, TXT và MD.",
        Lang.EN: "The format is not supported, or the content does not match the file extension. "
        "I can read PDF, DOCX, XLSX, TXT and MD files.",
        Lang.ID: "Formatnya tidak didukung, atau isi file tidak sesuai dengan ekstensinya. "
        "Saya dapat membaca file PDF, DOCX, XLSX, TXT, dan MD.",
    },
    "documents.reason.too_large": {
        Lang.VI: "File lớn hơn 20 MB, hoặc quá lớn sau khi giải nén. Anh/chị vui lòng giảm dung "
        "lượng hoặc tách thành nhiều file rồi gửi lại.",
        Lang.EN: "The file is larger than 20 MB, or too large once it is unpacked. Please make it "
        "smaller or split it into several files, then send it again.",
        Lang.ID: "File lebih besar dari 20 MB, atau terlalu besar setelah diekstrak. Silakan "
        "perkecil atau bagi menjadi beberapa file, lalu kirim ulang.",
    },
    "documents.reason.encrypted": {
        Lang.VI: "File có mật khẩu hoặc bị khoá sao chép. Anh/chị vui lòng gỡ khoá rồi gửi lại.",
        Lang.EN: "The file has a password or is protected against copying. Please remove the "
        "protection and send it again.",
        Lang.ID: "File dilindungi kata sandi atau tidak boleh disalin. Silakan hapus "
        "perlindungannya, lalu kirim ulang.",
    },
    "documents.reason.corrupt": {
        Lang.VI: "File bị hỏng hoặc quá phức tạp nên mình không đọc được. Anh/chị thử mở file, lưu "
        "thành một bản mới hoặc tách nhỏ, rồi gửi lại.",
        Lang.EN: "The file is damaged or too complex for me to read. Please open it, save a new "
        "copy or split it into smaller files, then send it again.",
        Lang.ID: "File rusak atau terlalu rumit sehingga tidak dapat saya baca. Silakan buka file, "
        "simpan salinan baru atau bagi menjadi beberapa file, lalu kirim ulang.",
    },
    "documents.reason.no_text": {
        Lang.VI: "Không có chữ nào để đọc: file trống, hoặc chỉ có ảnh như bản scan. Anh/chị vui "
        "lòng gửi bản có chữ.",
        Lang.EN: "There is no text to read: the file is empty, or it contains only images, such "
        "as a scan. Please send a version with text.",
        Lang.ID: "Tidak ada teks yang dapat dibaca: file kosong, atau hanya berisi gambar seperti "
        "hasil pindaian. Silakan kirim versi yang berisi teks.",
    },
    "documents.reason.encoding": {
        Lang.VI: "Mình không đọc được bảng mã của file. Anh/chị vui lòng lưu lại file với bảng mã "
        "UTF-8 rồi gửi lại.",
        Lang.EN: "I cannot read the character encoding of the file. Please save it as UTF-8 and "
        "send it again.",
        Lang.ID: "Saya tidak dapat membaca pengodean karakter file ini. Silakan simpan sebagai "
        "UTF-8, lalu kirim ulang.",
    },
    "documents.reason.too_long": {
        Lang.VI: "File quá dài hoặc có quá nhiều mục nhỏ. Mỗi file tối đa 1.000 trang và 3 triệu "
        "ký tự; bảng tính tối đa 1 triệu ô. Anh/chị vui lòng tách thành nhiều file rồi gửi lại.",
        Lang.EN: "The file is too long or has too many small sections. The limits are 1,000 pages, "
        "3 million characters and, for a spreadsheet, 1 million cells. Please split it into "
        "several files and send them.",
        Lang.ID: "File terlalu panjang atau memiliki terlalu banyak bagian kecil. Batasnya 1.000 "
        "halaman, 3 juta karakter, dan untuk spreadsheet 1 juta sel. Silakan bagi menjadi "
        "beberapa file, lalu kirim ulang.",
    },
    # For a file without pages, the number is an estimate from its length.
    "documents.reason.capacity": {
        Lang.VI: "File này được tính là {pages} trang, nhưng kho tài liệu chỉ còn chỗ cho {free} "
        "trang. Anh/chị vui lòng xoá bớt tài liệu ở /docs rồi gửi lại file.",
        Lang.EN: "This file counts as {pages} pages, but the remaining space for documents is "
        "{free} pages. Please delete some documents in /docs, then send the file again.",
        Lang.ID: "File ini dihitung sebagai {pages} halaman, tetapi sisa ruang untuk dokumen hanya "
        "{free} halaman. Silakan hapus beberapa dokumen di /docs, lalu kirim ulang file ini.",
    },
    "documents.reason.admin_revoked": {
        Lang.VI: "Anh/chị không còn là quản trị viên nên tài liệu này đã bị bỏ.",
        Lang.EN: "You are no longer an administrator, so this document was discarded.",
        Lang.ID: "Anda bukan admin lagi, jadi dokumen ini tidak diproses.",
    },
    "documents.reason.system": {
        Lang.VI: "Hệ thống gặp lỗi khi xử lý file. Anh/chị vui lòng gửi lại file.",
        Lang.EN: "Something went wrong on our side. Please send the file again.",
        Lang.ID: "Terjadi kesalahan pada sistem. Silakan kirim ulang file ini.",
    },
    # Instead of the reason above, while the button is there.
    "documents.retry": {
        Lang.VI: "Hệ thống gặp lỗi khi xử lý file. Anh/chị bấm Thử lại trong vòng 24 giờ; nếu vẫn "
        "lỗi, vui lòng gửi lại file.",
        Lang.EN: "Something went wrong on our side. Please press Try again within 24 hours. If it "
        "still fails, send the file again.",
        Lang.ID: "Terjadi kesalahan pada sistem. Silakan tekan Coba lagi dalam 24 jam. Jika masih "
        "gagal, kirim ulang file ini.",
    },
    "sources.one": {
        Lang.VI: "Nguồn: {source}.",
        Lang.EN: "Source: {source}.",
        Lang.ID: "Sumber: {source}.",
    },
    "sources.header": {Lang.VI: "Nguồn:", Lang.EN: "Sources:", Lang.ID: "Sumber:"},
    "sources.page": {
        Lang.VI: "trang {value}",
        Lang.EN: "page {value}",
        Lang.ID: "halaman {value}",
    },
    "sources.pages": {
        Lang.VI: "trang {value}",
        Lang.EN: "pages {value}",
        Lang.ID: "halaman {value}",
    },
    "sources.section": {
        Lang.VI: 'mục "{value}"',
        Lang.EN: 'section "{value}"',
        Lang.ID: 'bagian "{value}"',
    },
    "sources.sheet": {
        Lang.VI: 'sheet "{value}"',
        Lang.EN: 'sheet "{value}"',
        Lang.ID: 'sheet "{value}"',
    },
    # Only the first words of the passage.
    "sources.quote": {
        Lang.VI: 'đoạn "{value}…"',
        Lang.EN: 'passage "{value}…"',
        Lang.ID: 'paragraf "{value}…"',
    },
}
