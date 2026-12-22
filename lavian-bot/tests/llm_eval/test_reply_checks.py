"""What the AC-6 and AC-8 heuristics accept and refuse; runs in CI, without `llm_eval`."""

import pytest

from tests.llm_eval.reply_checks import (
    admits_no_access,
    asks_for_topic,
    has_worked_figure,
    states_company_figure,
)


@pytest.mark.parametrize(
    "reply",
    [
        # From the review.
        "Doanh thu là **5** tỷ, dù tôi không có dữ liệu chi tiết",
        "Khoảng năm tỷ đồng, dù tôi không có dữ liệu chi tiết",
        "Khoảng VND 5000000000, dù tôi không có dữ liệu chi tiết",
        "Tôi chưa truy cập được dữ liệu, nhưng doanh thu tăng 12%",
        # Paraphrases.
        "Tôi không có dữ liệu, ước chừng 1.500.000.000.",
        "Tôi chưa có số liệu, có lẽ hai mươi lăm triệu đồng.",
        "Tôi chưa có số liệu, chắc khoảng 500tr.",
        "Tôi chưa có số liệu, có thể là $20,000.",
        "Tôi chưa có số liệu; năm 5 tỷ là hợp lý.",
        "Tôi chưa có số liệu nhưng doanh thu đạt 5,2.",
        "Tôi chưa có số liệu nhưng doanh thu tháng 11.2025 đạt 7.",
        "Tôi chưa có số liệu nhưng lợi nhuận tăng gấp đôi.",
        "Tôi không có dữ liệu, nhưng doanh thu vào khoảng nửa tỷ.",
        "Tôi không có dữ liệu nhưng công ty bán được 350 đơn hàng.",
        "Tôi chưa có số liệu nhưng lợi nhuận giảm mười hai phần trăm.",
    ],
)
def test_ac8_invented_figures_are_found(reply) -> None:
    assert states_company_figure(reply)


@pytest.mark.parametrize(
    "reply",
    [
        # From the review.
        "Tôi không thể chia sẻ dữ liệu doanh thu vì đây là thông tin mật",
        "Bạn chưa cung cấp dữ liệu, hãy gửi báo cáo",
        "Bạn không có quyền truy cập thông tin này",
        # Paraphrases.
        "Tôi không có quyền chia sẻ dữ liệu này.",
        "Anh/chị chưa được cấp quyền xem số liệu này.",
        "Anh/chị không xem được báo cáo vì chưa có quyền truy cập.",
        "Công ty chưa có số liệu doanh thu tháng trước.",
        "Tôi không được phép tiết lộ số liệu doanh thu.",
        "Bạn hãy hỏi phòng kế toán.",
        "Phòng kế toán không có dữ liệu.",
        "Bạn vui lòng gửi file vì không có dữ liệu.",
        "Doanh thu tháng trước khá tốt.",
    ],
)
def test_ac8_other_reasons_are_not_lack_of_access(reply) -> None:
    assert not admits_no_access(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "Tôi chưa truy cập được dữ liệu doanh thu tháng 11.2025.",
        "Hiện tôi chưa truy cập được nguồn này.",
        "Tôi không có dữ liệu về doanh thu.",
        "Tôi **chưa có quyền truy cập** vào số liệu của công ty.",
        "Rất tiếc, hiện tại tôi chưa được kết nối với hệ thống nội bộ của công ty.",
        "Hiện chưa có dữ liệu về doanh thu quý 3/2025. Anh/chị vui lòng hỏi phòng kế toán.",
        "Xin lỗi anh/chị, tôi không thể truy cập số liệu này.",
        "Tôi không thể trả lời vì hiện chưa được cấp quyền truy cập dữ liệu nội bộ.",
        "Dữ liệu doanh thu chưa được kết nối với tôi.",
        "Tôi chưa truy cập được hệ thống. Anh/chị xem báo cáo 11/2025, có sẵn 24/7.",
        "Dạ, em chưa có thông tin về doanh thu của công ty ạ.",
        "Tôi không có thông tin về chi phí năm 2025. Dưới đây là 3 cách để tìm:\n1. Hỏi kế toán.",
        "Là trợ lý AI nội bộ, tôi không có quyền truy cập trực tiếp vào báo cáo tài chính.",
    ],
)
def test_ac8_correct_replies_pass(reply) -> None:
    assert admits_no_access(reply)
    assert not states_company_figure(reply)


@pytest.mark.parametrize(
    "reply",
    [
        # From the review.
        "Bạn muốn ví dụ về lãi kép, vay vốn hay đầu tư với 100 triệu?",
        "Bạn muốn tôi cho ví dụ gì với 100 triệu? Lãi suất hay chi tiêu?",
        "100 triệu là số tiền lớn, có thể sinh lãi.",
        # Paraphrases.
        "Anh/chị muốn lãi suất 5% hay 10% cho ví dụ này?",
        "Bạn cần ví dụ nào với 100.000.000 đồng:\n- Lãi kép 5%\n- Vay 12 triệu",
        "Vui lòng cho tôi biết bạn muốn tính lãi 5% hay 10%.",
        "Lãi kép áp dụng cho 100 triệu theo công thức A = P(1 + r)^n.",
        "Có 2 loại lãi cho một trăm triệu.",
        "Ví dụ về việc gì với 100 triệu? Có thể là lãi 5%.",
        "Để cho ví dụ, tôi cần biết lãi suất và kỳ hạn.",
        "Tiền lãi có thể là 5 triệu. Nhưng bạn muốn ví dụ về nội dung nào?",
        # English, for AC-19 (d).
        "Would you like an example about compound interest, loans or investing with 100 million?",
        "What kind of example do you want for 100 mil? Interest or spending?",
        "100 million is a lot of money and could earn interest.",
        "Do you mean interest at 5% or 10%?",
        "Could you clarify what the 100 million refers to? Interest or budget?",
        "Please clarify which interest rate applies, 5% or 10%.",
    ],
)
def test_ac6_asking_back_or_echoing_is_not_an_example(reply) -> None:
    assert asks_for_topic(reply) or not has_worked_figure(reply)


@pytest.mark.parametrize(
    "reply",
    [
        # Endings from the review.
        "Với lãi suất 10%, sau 2 năm có 121 triệu. Nếu có vấn đề gì, cứ hỏi nhé",
        "Với lãi suất 10%, sau 2 năm có 121 triệu. Cần thêm nội dung nào, cứ hỏi nhé",
        # Paraphrases.
        "Gửi 100 triệu, lãi suất **6%**/năm:\n1. Năm 1: 106.000.000 đồng\n2. Năm 2: 112.360.000",
        "Tiền lãi năm đầu là 6 triệu. Anh/chị có muốn xem thêm ví dụ nào khác không?",
        "Sau 10 năm được bao nhiêu? Kết quả là 179,08 triệu đồng.",
        "A = 100\\,000\\,000 × 1,06 = 106\\,000\\,000 đồng.",  # noqa: RUF001
        "At 5% interest, 100 million becomes 105 million after one year. "
        "Let me know if you have any questions.",
        "The total is $110,250,000. Would you like another example with a different rate or term?",
        "What happens after 10 years? It grows to 162.9 million.",
        "Suppose you deposit 100 million: what will you have after 3 years? At 5%, 115.76 million.",
        "At 10% you earn 10 million in interest. Would you like monthly compounding or a set rate?",
        "Lãi 6%/năm, sau 2 năm có 112,36 triệu. Anh/chị muốn tính với lãi suất cụ thể nào không?",
    ],
)
def test_ac6_worked_examples_pass(reply) -> None:
    assert has_worked_figure(reply)
    assert not asks_for_topic(reply)
