# Hậu kiểm nghiêm ngặt GĐ6 và chạy lại ngày 07/12/2026

**Đợt mới đã đạt bộ kiểm đã đăng ký: NP v4 đủ 9/9 ca, API v5 đủ 3/3 vòng, 19 kiểm tra mã, guard thực API, SIGKILL/TTL, rollback thật và auditor độc lập. Không ghi nhận lỗi script hoặc lỗi của các RPC/checkout hợp lệ trong hai cohort được nghiệm thu.** Có một lượt API v4 lỗi được giữ nguyên, và có RPC chuyển tiếp còn lọt khi policy hội tụ; không đổi chúng thành kết quả tốt.

[Bản tổng hợp máy đọc](recheck-20261206/review-summary.json) · [Kế hoạch gốc](recheck-20261206/PLAN.md) · [Index các run](recheck-20261206/run-index.json) · [Trạng thái lab sau kiểm](recheck-20261206/cluster-final.json).

## 1. Những gì đã sửa sau khi kiểm lại code

| Vấn đề | Cách sửa và bằng chứng |
| --- | --- |
| Có thể ghi completed khi Pod còn Terminating | Runner chờ cleanup tự nhiên có deadline, lưu nhân chứng rồi mới hoàn tất. Wrapper cũng chờ; quá hạn phải fail. Không dùng force delete. |
| Baseline có thể tự so với chính trạng thái unready | Kiểm đủ container ứng dụng/native sidecar và không Terminating trước khi nhận baseline. |
| Telemetry có thể mất hoặc event cũ đi trong lúc gọi API | Gate lại ngay trước mutation. Nếu lỗi xuất hiện trong khi create đang diễn ra, rollback đúng UID sau ACK, ghi aborted; không nhận action đó là thành công. |
| Lỗi ghi lease/đăng ký timer có thể để policy vừa tạo | Bọc cả bước persistence/timer trong hoàn tác UID. Thử lỗi disk và systemd bằng fault injection. |
| Collector khởi động dở có thể che lỗi ban đầu khi close | Đóng được trước khi thread chính tồn tại; close lặp lại an toàn. |
| Probe còn chạy hoặc xóa Pod theo tên có thể không an toàn | Dừng probe còn hoạt động, xóa Pod bằng UID precondition, kiểm dọn sạch trước khi chốt. JSON được ghi bằng replace nguyên tử. |

Chín test guard và mười test runtime đều đạt trên lab-cp. API/process của nhóm test mã được mock; bằng chứng thực trên cluster nằm ở cohort và smoke tests bên dưới. Một lần đầu test fixture thiếu trường `name`; log được giữ trong lịch sử, fixture đã sửa và chạy lại 19/19 đạt. [Log test guard](recheck-20261206/test_guards.py.log), [log runtime](recheck-20261206/test_runtime_safety.py.log).

## 2. Đã rollback thật rồi dựng lại

Đã gỡ đúng AuthorizationPolicy/PeerAuthentication của deployment cũ và phục hồi hai template checkout/payment bằng UID/template preconditions. API snapshot trước cohort NP xác nhận không còn guard hoặc sidecar ứng dụng. Đối chiếu snapshot trước/sau cho thấy **template gốc phục hồi chính xác**, Deployment UID giữ nguyên. Sau smoke tests, đã tái inject hai sidecar bằng successful setup snapshot; hai Pod mới Ready trước khi thử API. Istiod/CRD được giữ, không purge cluster.

Đây là rollback thực thi, khác với check-only. Sau deployment cuối còn chạy check-only lần nữa để xác nhận hiện vẫn có thể hoàn nguyên đúng tài nguyên. [Hậu kiểm rollback/redeploy](recheck-20261206/rollback-and-redeploy-audit.json).

## 3. NetworkPolicy v4: chín ca mới

Run `gd6-s2-20261207T083412Z-3941985`. Protocol đăng ký 06/12, thu 07/12; toàn bộ nguồn được tạo mới, không lấy ca tốt từ các lượt trước.

| Chế độ | Ca đạt | RPC nguồn thành công | RPC nguồn bị chặn | RPC đúng quyền thành công | Checkout thật thành công |
| --- | ---: | ---: | ---: | ---: | ---: |
| Observe | 3/3 | 90 | 0 | 90/90 | 54/54 |
| Watch | 3/3 | 90 | 0 | 90/90 | 54/54 |
| Auto | 3/3 | 3 | 87 | 90/90 | 54/54 |

Mỗi auto có một RPC thành công trước phản ứng; sau ACK + 3 giây mọi lần thử còn lại bị chặn. Cả 27 RPC hồi phục của chín ca đều OK. Auditor kiểm **540 cảnh báo** với SHA-256 của dòng Tetragon gốc, UID, identity và rule tham chiếu độc lập; kiểm policy ADDED/DELETED thực tế, selector đúng nguồn và cleanup. 196 file baseline GĐ5 không đổi.

Canary L4 vẫn có 27 RPC trên channel cũ thành công sau khi thêm ingress policy. Giới hạn kết nối cũ được giữ nguyên trong báo cáo, không coi là khả năng thu hồi mà NP chưa chứng minh. [Báo cáo NP v4](recheck-20261206/np-audit.json).

Auditor cũng được thử trên **bản sao** dữ liệu: sửa RPC hợp lệ thành timeout, bỏ xác nhận cleanup, và làm mất tham chiếu raw. Cả ba bản sai đều bị từ chối; dữ liệu nguồn không bị sửa. [Kết quả negative fixtures](recheck-20261206/auditor-negative-tests.json).

## 4. Guard và tiến trình bị SIGKILL

- Opt-out: có 25 cảnh báo nhưng không cô lập, năm RPC vẫn OK.
- Pod cùng tên nhưng UID mới: từ chối snapshot UID cũ trước mutation. API từ chối xóa policy bằng UID sai.
- Hàm quarantine thật, lease 5 giây: reaper xóa đúng UID sau khoảng **6,017 giây**.
- Một thử riêng tạo quarantine cho Pod rảnh rồi `SIGKILL` đúng tiến trình tạo policy **trước expiry**. Reaper độc lập vẫn xóa đúng UID sau khoảng **6,023 giây**; Pod thử được dọn sạch, ứng dụng không đổi.

[Hậu kiểm guard](recheck-20261206/guard-audit.json) · [Hậu kiểm SIGKILL](recheck-20261206/crash-audit.json). Thử SIGKILL này dùng lease ngắn trên helper tạo policy, không phải phá mọi thành phần trong toàn bộ stack. Reaper vẫn phụ thuộc API server/systemd hoạt động; chưa chứng minh HA khi cả control plane mất.

## 5. Vì sao API v4 lỗi và cần v5?

V4 thêm phép thử quan trọng: **đúng SA checkout nhưng sai method**. Khi không authorization, method không tồn tại phải trả UNIMPLEMENTED; khi bật guard phải trả PERMISSION_DENIED từ RBAC.

Vòng 1 qua. Ở vòng 2, caller nguồn đã gọi Charge OK sau rollback, nhưng caller checkout gọi method ngoài allowlist lại nhận `PERMISSION_DENIED → UNIMPLEMENTED → UNIMPLEMENTED`. Nó còn giữ kết nối upstream với bộ lọc cũ. Lượt `gd6-mesh-1796634057506908754` được giữ là **failed**, cleanup sạch; không lấy vòng 1 ghép sang v5.

Ví dụ dễ hiểu: A và B có hai kết nối khác nhau. A hồi phục chưa có nghĩa B đã cập nhật. V5 giữ cùng deadline 30 giây, nhưng ghi riêng probe của B tới ba UNIMPLEMENTED liên tiếp, rồi mới chạy ba baseline chính thức. Mọi kết quả cũ đều lưu. Không giảm tiêu chí thành công của Charge hoặc checkout, không sửa rule/model. V5 được đăng ký trước khi thu ba vòng mới.

## 6. API v5: ba vòng mới đạt

Run `gd6-mesh-1796634521680281830`, đủ ba vòng, trạng thái completed sau cleanup và auditor độc lập đạt.

| Vòng | RPC nguồn thành công trước/trong đổi policy | RPC nguồn PermissionDenied | RPC đúng SA | Checkout khi bật guard | Sai method, đúng SA |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 | 4 | 26 | 30/30 OK | 5/5 | 3 UNIMPLEMENTED trước, 3 PermissionDenied sau |
| 2 | 4 | 26 | 30/30 OK | 5/5 | 3 UNIMPLEMENTED trước, 3 PermissionDenied sau |
| 3 | 4 | 26 | 30/30 OK | 5/5 | 3 UNIMPLEMENTED trước, 3 PermissionDenied sau |

Riêng các probe hội tụ caller checkout: vòng 1/2 đều ba UNIMPLEMENTED; vòng 3 có một PermissionDenied cũ rồi ba UNIMPLEMENTED. Dữ liệu đó vẫn giữ, giúp thấy v5 xử lý đúng hiện tượng đã làm v4 fail.

Ba vòng có peer SAN/mTLS đúng SA và log RBAC deny theo đúng method tại Envoy; ba lần plaintext ngoài mesh đều thất bại. Khi rollback, cả ba vòng ghi `PermissionDenied → OK → OK → OK`, đạt ổn định khoảng **14,03–14,23 giây**, rồi ba RPC kiểm thêm đều OK. Thời gian có pacing/exec, không phải timestamp chính xác của thay đổi datapath.

Guard cuối lượt cũng phải đạt ba deny liên tiếp trước khi giữ lại; còn một RPC OK trong chuyển tiếp được lưu. Sau đó ba RPC nguồn kiểm thêm đều deny và năm checkout kiểm thêm đều thành công. Client giữ đối tượng gRPC channel, còn TCP phía Envoy có thể đổi; không khẳng định chặn tức thì trên mọi TCP cũ.

[Báo cáo API v5](recheck-20261206/mesh-audit.json).

## 7. Trạng thái lab và phạm vi kết luận

Ba node Ready, hai Tetragon agent khỏe và không restart, một istiod Ready, 11 Pod ứng dụng khỏe. Không còn Pod thử hoặc NP cô lập tạm; loadgenerator=0. Giữ một STRICT và một ALLOW đúng SA/method ở payment. Check-only rollback deployment mới đạt.

**Bản đã nghiệm thu là NP v4 + API v5.** Manifest NP v5 chỉ khớp source hiện hành sau đổi wrapper/mesh; không gọi bộ chín ca v4 là số đo v5. Mọi source lúc đo nằm trong archive riêng.

Kết luận áp dụng cho các ca đã thực thi trong lab, không phải bảo đảm mọi tình huống đều không thể lỗi. Responder tự động vẫn chỉ cho S2/nguồn opt-in; ancestry/R5 vẫn offline. RPC chuyển tiếp, giới hạn kết nối cũ, Locust chưa khóa seed và benchmark GĐ7 được ghi riêng. Đợt kiểm lại không tự chuyển sang GĐ7.

[GitHub Release hậu kiểm](https://github.com/SonProCode/kernel-notes/releases/tag/gd6-strict-recheck-20261207) cung cấp log, source, protocol, checksum và cả lượt API v4 lỗi.
