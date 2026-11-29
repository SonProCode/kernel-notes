# Danh mục feature GĐ5 v1

W là history_seconds; S là step_seconds. Mỗi hàng thuộc một Pod UID trong một run. Các ID chỉ để join; chỉ cột trong primary allowlist được làm X.

| Cột | Ý nghĩa |
| --- | --- |
| event_count | Số sự kiện quan sát được thuộc năm loại hỗ trợ |
| tcp_attempt_count | Số lần thử TCP tại hook entry; không phải số kết nối thành công |
| tcp_attempt_rate | tcp_attempt_count / W, lần thử/giây |
| tcp_send_count | Số sự kiện tcp_sendmsg, không phải số packet/request |
| tcp_send_rate | tcp_send_count / W, sự kiện/giây |
| bytes_requested_sum | Tổng đối số yêu cầu gửi; null nếu có send thiếu đối số |
| bytes_requested_rate | bytes_requested_sum / W, byte yêu cầu/giây |
| distinct_destination_ips | Số IP đích chuẩn hóa trên sự kiện TCP có socket |
| distinct_destination_ports | Số cổng đích trên sự kiện TCP có socket |
| distinct_destination_services | Số Service đích ánh xạ được bằng IP + cổng |
| service_destination_count | Số sự kiện TCP có đích Service đã ánh xạ |
| node_destination_count | Số sự kiện TCP tới IP node và không khớp cổng Service |
| other_destination_count | Số sự kiện TCP có IP hợp lệ ngoài đích Service/node; không gọi là Internet |
| unresolved_destination_count | Số sự kiện TCP thiếu/không chuẩn hóa được đích hoặc ánh xạ mơ hồ |
| process_exec_count | Số sự kiện exec quan sát trong W, không phải số process sống |
| process_exit_count | Số sự kiện exit quan sát trong W |
| exec_rate | process_exec_count / W, sự kiện/giây |
| distinct_exec_binaries | Số binary khác nhau trên các sự kiện process_exec |
| shell_exec_count | Exec có basename trong danh mục shell tĩnh; không tự đồng nghĩa attack |
| network_tool_exec_count | Exec có basename trong danh mục công cụ mạng tĩnh |
| sensitive_file_permission_count | Số hook file permission trong policy đường dẫn đã cấu hình |
| file_return_allowed_count | Số file hook có return == 0; null nếu có file hook thiếu return |
| file_return_denied_count | Số file hook có return < 0; null nếu có file hook thiếu return |
| tcp_socket_missing_count | Số sự kiện TCP thiếu IP hoặc cổng đích |
| tcp_send_bytes_missing_count | Số tcp_send không có bytes_requested hợp lệ |

Nguồn: native kernel event và snapshot của chính run. Giá trị 0 mô tả số sự kiện quan sát được; không mô tả mọi hoạt động kernel. Mọi feature đều có trên schema 4/5/6 sau khi bổ sung byte từ raw.

Hai cột cạnh khai báo nằm ở exploratory riêng: coverage source role của Pod tạm không đủ để dùng làm feature chính. Không biến nguồn không xác định thành cạnh bị cấm.
