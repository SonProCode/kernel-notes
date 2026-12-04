# Lượt pilot v1 được giữ nguyên

Run `gd6-s2-20261204T054135Z-2167041` dừng ở watch-only sau một control thành công. Native capture và bộ phát hiện không báo lỗi, không có action tự động. API witness chỉ ghi policy L4 tĩnh tạo/xóa trước đó.

Cả probe nguồn và probe ServiceAccount checkout đều timeout ở bốn RPC cuối với deadline 1 giây. Shopping vẫn xác nhận đủ 18/18 đơn nhưng một hành trình kéo dài 8,49 giây. Các RPC recovery sau đó thành công. Đây là bằng chứng độ trễ thoáng qua, chưa xác định nguyên nhân hạ tầng; không quy timeout thành chặn policy. Cleanup không có lỗi.

V2 dùng deadline 3 giây và khoảng cách tối thiểu 2 giây giống client S2 GĐ4. Tiêu chí nguồn hợp lệ, checkout và rollback vẫn giữ nghiêm ngặt. Chạy mới cả chín case; không kế thừa control đạt của v1. Giữ archive v1 và commit nguồn `bfda070` để tái hiện; thay đổi này thuộc probe/transport GĐ6, không thay detector v2.1.
