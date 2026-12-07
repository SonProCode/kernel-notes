# Hướng dẫn GĐ6 cho người mới

## Hiểu đường đi trước khi chạy

GĐ5 tạo bộ phát hiện. GĐ6 thêm hành động sau phát hiện. Ví dụ: một Pod thử nghiệm dùng ServiceAccount `default` gọi payment; ma trận quyền chỉ cho `checkoutservice` gọi payment. Tetragon ghi hoạt động TCP, adapter đối chiếu UID của Pod với Kubernetes để lấy ServiceAccount thật, rule đã khóa phát cảnh báo, actuator mới tạo policy cô lập nguồn.

Một sự kiện `tcp_connect` chỉ là lần thử kết nối. Nó không chứng minh thanh toán thành công. Vì vậy mỗi lượt có thêm biên nhận gRPC chứa mã lỗi/transaction UUID, thử mua hàng thật qua frontend, và log policy thực tế từ API. Biên nhận dùng chấm kết quả sau đo; không đi vào bộ phát hiện.

Ba chế độ của pilot NetworkPolicy:

| Chế độ | Đọc Tetragon | Chạy rule | Tạo policy |
| --- | --- | --- | --- |
| `observe` | Có | Không | Không |
| `watch` | Có | Có | Không |
| `auto` | Có | Có | Có, tối đa một nguồn đã opt-in |

`observe` vẫn có collector và parser, nên đây không phải baseline "không cài telemetry". Mỗi vòng chạy đủ ba chế độ, thứ tự thay đổi; nguồn được tạo mới. Cùng image, 30 RPC/nguồn, 30 RPC hợp lệ, 18 hành trình mua hàng và ba RPC hồi phục. Ba vòng chỉ là pilot tái lập, chưa đủ cho kết luận thống kê hiệu năng cuối luận văn.

## Những thứ cần có trên lab-cp

Thư mục làm việc là `~/Testbed_Online_Boutique`, chứa `mitigation/`, `experiments/`, `telemetry/`. Chạy lệnh ở máy control plane, không chạy Python điều khiển cluster trực tiếp trên Windows. Trên Windows, SSH vào trước:

```powershell
ssh sonth32@192.168.141.142
```

Sau đó trên VM:

```bash
cd ~/Testbed_Online_Boutique
sudo python3 mitigation/00-preflight.py
python3 -m pip install --no-deps --target mitigation/vendor pyarrow==24.0.0
sudo python3 mitigation/test_guards.py
```

PyArrow được core offline import khi nạp module; adapter S2 không tính cửa sổ Parquet trong đường phản ứng. Cài vào `mitigation/vendor`, không thay package Python hệ thống. Nếu thư mục đã có đúng phiên bản thì bỏ qua bước cài; đừng ghi đè tùy tiện môi trường đã đo. Các wheel/proto S2 offline trong `experiments/s2/` phải còn nguyên. Không dùng `pip install -U` trong lúc đo.

Giữ loadgenerator ở 0, không chạy song song script GĐ4/GĐ5/GĐ6. Script giữ khóa hệ điều hành, nhưng người dùng vẫn có thể can thiệp bằng kubectl; vì vậy không tự scale/apply/delete trong lúc đo.

## Tái hiện pilot NetworkPolicy

```bash
sudo python3 mitigation/launch_pilot.py np
```

Đây là lệnh **thực thi**: tạo Pod thử, bật Locust 10 users, warm-up 120 giây, thử policy tĩnh, rồi chạy chín ca và dọn tài nguyên của lượt. Không cần port-forward để sinh tải. Giữ terminal hoặc chạy qua `systemd-run` như ví dụ dưới để tránh mất phiên SSH làm gián đoạn:

```bash
sudo systemd-run --unit="gd6-np-$(date -u +%Y%m%dT%H%M%SZ)" \
  --property=WorkingDirectory="$PWD" --property=RuntimeMaxSec=45min \
  --property=TimeoutStopSec=180 --property=KillMode=control-group \
  /usr/bin/python3 mitigation/launch_pilot.py np
```

Script in đường dẫn `runs/gd6-s2-...`. Xem `status.json`: `setup` đang chuẩn bị, `running` đang đo, `completed` mới là chạy đủ. Phải đồng thời có `cleanup_errors: []` và đủ chín `cases`. `failed` không được đổi tay thành completed. Lần v1 lỗi vẫn giữ trong [PILOT-V1-FAILURE.md](PILOT-V1-FAILURE.md).

`launch_pilot.py` bọc runner, tự chụp context Service/EndpointSlice, ghi API watch trong thư mục run và chụp trạng thái cuối. Nó chỉ làm nhân chứng, không truyền dữ liệu chấm kết quả cho detector. Nếu gọi trực tiếp `run_s2.py` thay vì wrapper, **trước khi intervention** cần tự mở một terminal ghi API watch và lưu context. Mẫu:

```bash
sudo k3s kubectl -n boutique get networkpolicies \
  --watch --output-watch-events -o json > policy-watch.jsonstream
```

Lưu stream vào thư mục run sau khi đường dẫn được tạo, không ghi đè file đã có. `observer-service-context.json` chứa `observed_ns`, `payment` (Service) và `slices` (EndpointSlice list) chụp trước intervention. [collect_gd6.py](../../tools/collect_gd6.py) chờ trạng thái kết thúc, dừng witness do người dùng chỉ định, chụp trạng thái cuối, kiểm nguồn theo protocol, đóng gói, tải và kiểm SHA-256. Mật khẩu nhận từ prompt hoặc biến môi trường; không ghi vào Git.

Trên máy quản trị có Paramiko, dùng đúng tên run/unit của mình:

```powershell
python tools/collect_gd6.py --run TEN_RUN --unit TEN_UNIT_PILOT --destination Testbed_Online_Boutique/derived/TEN_THU_MUC_MOI
python Testbed_Online_Boutique/mitigation/audit_s2.py DUONG_DAN_RUN_DA_GIAI_NEN --report BAO_CAO_MOI.json
```

Auditor đọc dữ liệu gốc, đối chiếu hash của từng event cảnh báo, chấm lại rule bằng implementation tham chiếu độc lập, kiểm policy thực đã thêm/xóa và hiệu ứng client. Thiếu witness/context không đủ điều kiện nhận chứng chỉ từ auditor. Không chỉ nhìn `passed` do runner tự ghi.

`--unit` chờ wrapper systemd kết thúc cả cleanup/chụp witness trước khi đóng gói, tránh nhầm lúc runner vừa ghi completed nhưng Pod còn Terminating. Nếu chạy trực tiếp và tạo unit API watch riêng, thêm `--witness TEN_UNIT_WATCH` để collector dừng đúng unit đó. Không dùng tên unit của một công việc khác. Khi tải mesh, chấm bằng `audit_mesh.py`; `audit_s2.py` dùng cho NP.

## Cơ chế cô lập và các chốt bảo vệ

NetworkPolicy có `Ingress` và `Egress` rỗng chọn **một label ngẫu nhiên riêng của nguồn**. Hiệu quả là cắt lưu lượng được policy này cô lập theo trạng thái NetworkPolicy của lab. Kubernetes cộng quyền giữa các policy; pilot yêu cầu ban đầu không có policy khác. Không đem kết quả này áp cho cluster đã có allow-all.

Adapter chỉ tự tác động Pod độc lập trong `boutique`, có annotation `lab.kernel-notes.io/allow-quarantine=true`, UID vẫn còn đúng, selector chỉ trúng một Pod, không hostNetwork và không thuộc controller. Các danh tính checkout/frontend/payment được bảo vệ. Đây là phạm vi opt-in của lab; không phải controller sản xuất đã bảo vệ mọi workload.

Mỗi policy có owner/run ID, UID và lease 120 giây. Một timer systemd riêng xóa đúng UID khi hết hạn, ngay cả khi tiến trình collector/controller chết. Bản hiện hành đặt `AccuracySec=1s`, `RandomizedDelaySec=0`; đây là lịch hệ điều hành, không phải bảo đảm real-time cứng. Xóa sử dụng `DeleteOptions.preconditions.uid`: nếu tên policy được tái sử dụng với UID khác, API từ chối. Kết thúc bình thường rollback ngay rồi kiểm ba RPC hồi phục. Không xóa Pod ứng dụng.

Số đo chín ca đầu tiên thuộc protocol v2 ngày 04/12. V3 sửa timer/native-sidecar health; **NP đã đo lại đủ bằng v4**, thêm kiểm telemetry trước mutation, hoàn tác khi lỗi ghi lease/timer, cleanup có nhân chứng và baseline thực sự khỏe. Rule/model không đổi. Wrapper hiện dùng manifest NP v5 để khớp source hiện hành sau đổi phần mesh; enforcement NP không đổi nhưng chưa gọi bộ chín ca v4 là số đo v5. Protocol cũ/source lúc đo nằm trong archive; không sửa hash protocol cũ để chạy với source mới.

Chạy kiểm thử bổ sung sau pilot, trước khi cài mesh:

```bash
sudo python3 mitigation/run_guard_smoke.py
```

Nó thử opt-out có cảnh báo nhưng không chặn, Pod cùng tên đổi UID, API từ chối xóa sai UID, và timer thật từ hàm `quarantine` tự hết hạn sau lease ngắn trên Pod thử riêng đang rảnh. Không chạy đồng thời với lượt đo chính.

Để dùng adapter riêng, mặc định chỉ quan sát:

```bash
sudo python3 mitigation/controller.py --mode watch --seconds 60
```

Đọc `--help` trước khi dùng `auto`. Không bật lâu dài không giám sát; mỗi lần chỉ tối đa một nguồn. Tất cả rule process ancestry và R5 vẫn chạy offline; controller live ở đây chỉ nối rule **S2 về danh tính caller tới payment**.

## Mesh và quyền API là một thí nghiệm khác

NetworkPolicy chỉ dựa trên IP/cổng/label. Nó không xác thực ServiceAccount bằng chứng chỉ, không hiểu `Charge`, và trong lab này channel HTTP/2 đã mở có thể tiếp tục gọi. Vì vậy nhánh Istio kiểm riêng mTLS (xác thực hai chiều) và AuthorizationPolicy (quyền mỗi request).

`setup_mesh.py` cài Istio 1.32.1 minimal bằng binary đã kiểm SHA, chỉ inject checkout/payment, giữ snapshot template trước thay đổi. Không bật injection cho toàn namespace. `PeerAuthentication STRICT` ở payment từ chối plaintext. `AuthorizationPolicy ALLOW` chỉ cho `boutique/checkoutservice` gọi POST `/hipstershop.PaymentService/Charge` trên cổng 50051. Caller thử đã có mTLS nhưng mang SA `default`: trước ALLOW phải gọi được, sau ALLOW phải nhận `PERMISSION_DENIED`. Probe hợp lệ dùng SA checkout nhưng **label khác checkout** để không gia nhập nhầm Service của ứng dụng.

Nếu dựng lại trên máy mới, tải bản Linux amd64 từ release chính thức, kiểm SHA rồi giải nén binary. Không đưa file tải về vào Git:

```bash
mkdir -p mitigation/bin
curl -fL https://github.com/istio/istio/releases/download/1.32.1/istio-1.32.1-linux-amd64.tar.gz -o /tmp/istio-1.32.1.tar.gz
echo '8bacf029d2aa34503d0af3ed90e4fb1d2721d461840aa4557c0e858a0e3abb50  /tmp/istio-1.32.1.tar.gz' | sha256sum -c -
tar -xOf /tmp/istio-1.32.1.tar.gz istio-1.32.1/bin/istioctl > mitigation/bin/istioctl-1.32.1
chmod 755 mitigation/bin/istioctl-1.32.1
```

```bash
sudo python3 mitigation/setup_mesh.py --istioctl mitigation/bin/istioctl-1.32.1
sudo python3 mitigation/launch_pilot.py mesh
```

Nếu đã rollback template từ một setup thành công nhưng còn istiod/CRD của chính lab này, dùng snapshot setup đó để xác minh UID/template/version và tái inject:

```bash
sudo python3 mitigation/setup_mesh.py --istioctl mitigation/bin/istioctl-1.32.1 \
  --reuse-control-plane runs/TEN_SETUP_THANH_CONG/snapshot.json
```

Chỉ chạy sau khi bộ NP hoàn tất và đã thu bằng chứng. Bộ NP yêu cầu môi trường không mesh; muốn tái hiện NP sau mesh phải rollback policy/template trước và xác nhận trạng thái sạch. Không trộn kết quả hai môi trường.

Injection rollout tạo Pod checkout/payment mới với UID mới. Không lấy UID hiện tại đi sửa metadata của dataset GĐ4/GĐ5 cũ. Mesh còn thêm tiến trình Envoy và thay đổi đặc trưng kết nối; mô hình R5 học trên baseline không mesh chưa được chứng minh tương đương ở môi trường này. Nhánh live GĐ6 dùng rule danh tính S2; đánh giá R5/overhead khi có mesh cần cohort riêng ở GĐ7.

Mesh pilot áp policy theo lịch để kiểm thực thi API; **không gọi đó là policy do detector tự sinh**. Tự động hóa đã được kiểm ở nhánh NP. Ba vòng mesh giữ cùng đối tượng gRPC channel ở client, có thử TLS plaintext, caller hợp lệ, checkout thật và hồi phục. Envoy có thể drain/đổi TCP phía server; log lưu connection ID để thấy giới hạn này. Wrapper hiện dùng protocol mesh **v5**: giữ tiêu chí hội tụ 30 giây/ba kết quả liên tiếp rồi probe kiểm thêm; có cleanup thật, thử đúng SA nhưng sai RPC path và ghi riêng hội tụ baseline của caller đó. Không bỏ lỗi hay RPC lọt trong hội tụ, không coi API ACK là datapath đã sẵn sàng. Sau thành công, script giữ STRICT + ALLOW ở payment, dọn probe và đưa Locust về 0. Khi lỗi nó gỡ policy của mình; mesh vẫn còn để kiểm tra. Rollback policy bằng đúng file lease qua `rollback_mesh.py`, rồi STRICT theo UID/owner và template qua `setup_mesh.py --rollback runs/.../snapshot.json` sau khi đã gỡ các guard liên quan.

Thử sai method dùng SA checkout hợp lệ nhưng gọi `/hipstershop.PaymentService/NotAnAllowedMethod`: khi chưa có authorization phải nhận `UNIMPLEMENTED` từ server (method không tồn tại), khi bật guard phải nhận `PERMISSION_DENIED` từ proxy. Đây là negative control có chủ đích, không tính là lỗi của luồng Charge hợp lệ. Mỗi vòng có ba lần trước và ba lần sau; auditor kiểm cả log proxy theo đúng peer/method.

Hai caller có thể giữ hai kết nối upstream khác nhau. Sau khi xóa policy, caller nguồn gọi Charge thành công chưa chứng minh caller checkout đã hết bộ lọc method cũ. V5 ghi probe chuyển tiếp của caller checkout đến ba UNIMPLEMENTED liên tiếp trong 30 giây, rồi mới đo ba baseline chính thức; mọi PermissionDenied cũ vẫn được giữ. Không dùng hồi phục của một caller suy ra cả mesh đã hội tụ.

Sau guard smoke, có thể kiểm timer còn hoạt động khi tiến trình tạo policy chết đột ngột bằng `sudo python3 mitigation/run_crash_smoke.py`. Script chỉ cô lập Pod thử rảnh với lease 5 giây, SIGKILL đúng child của mình rồi chờ reaper độc lập; không kill ứng dụng hoặc Tetragon. Chỉ chạy trước mesh, khi không có lượt đo khác.

Với gRPC, HTTP có thể vẫn là `200` khi RPC trả `PERMISSION_DENIED`. Đọc thêm gRPC status và chi tiết `rbac_access_denied...` tại Envoy, không suy từ HTTP 200 rằng thanh toán đã thành công. Biên nhận thành công của probe phải có mã OK và transaction UUID; checkout thật phải thấy trang xác nhận đơn hàng.

Pilot cố định fixture và nội dung RPC theo chỉ số request; Locust nền giữ cấu hình 10 users/rate 1 và hành trình mẫu. Locust nền chưa khóa random seed, nên chuỗi hành trình không giống từng request giữa các ca. Không dùng pilot này để suy ra overhead nhân quả; cohort hiệu năng GĐ7 cần kiểm soát nguồn tải/seed và thời gian warm-up riêng.

Để rollback cả cấu hình bảo vệ đã giữ sau pilot, dùng script chỉ xóa đúng policy/UID/owner và phục hồi đúng hai template snapshot; nó từ chối nếu có thay đổi ngoài lượt triển khai:

Thêm `--check-only` để chỉ kiểm UID, ownership và template trước khi quyết định hoàn nguyên. Chế độ này lưu báo cáo mới, không đổi tài nguyên cluster.

```bash
sudo python3 mitigation/rollback_deployed.py \
  --run runs/TEN_RUN_MESH_THANH_CONG \
  --setup-snapshot runs/TEN_SETUP_THANH_CONG/snapshot.json
```

Istiod/CRD vẫn được giữ. Lệnh rollback làm mất cấu hình bảo vệ payment vừa triển khai, chỉ dùng khi muốn quay lại lab không sidecar. Sau đó kiểm lại Pod và checkout trước khi đo mới. Bộ số liệu đã công bố vẫn dùng snapshot môi trường lúc đo.

Các nguồn chính thức: [Kubernetes NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/), [Istio AuthorizationPolicy](https://istio.io/latest/docs/reference/config/security/authorization-policy/), [Istio PeerAuthentication](https://istio.io/latest/docs/reference/config/security/peer_authentication/), [bản Istio được hỗ trợ](https://istio.io/latest/docs/releases/supported-releases/).

## Tự xem lab sau khi triển khai

```bash
sudo k3s kubectl get nodes
sudo k3s kubectl -n boutique get pods -o wide
sudo k3s kubectl -n istio-system get deployment istiod
sudo k3s kubectl -n boutique get peerauthentications,authorizationpolicies,networkpolicies
sudo k3s kubectl -n boutique get authorizationpolicies -o yaml
```

Sau triển khai đạt, checkout/payment có ứng dụng và proxy (`2/2`), các service khác giữ cấu trúc cũ. Có STRICT và ALLOW ở payment; các policy cô lập tạm của lượt đo phải đã dọn. Bộ điều khiển tự động đã được kiểm qua các lượt có thời hạn; script không để một responder auto chặn vô thời hạn sau khi nghiệm thu. Guard API tĩnh được giữ lại.

Muốn xem người dùng bình thường mua hàng trên Grafana, khi **không có lượt đo đang chạy** có thể bật lại bộ sinh tải mẫu:

```bash
sudo k3s kubectl -n boutique scale deployment/loadgenerator --replicas=1
sudo k3s kubectl -n boutique logs deployment/loadgenerator --tail=30
```

Trước khi chạy pilot mới, đưa nó về 0. Port-forward frontend/SSH tunnel đã dùng trước đây vẫn áp dụng; việc thêm proxy checkout/payment không biến frontend ClusterIP thành NodePort. Khi chỉ muốn tự thao tác trình duyệt:

```bash
sudo k3s kubectl -n boutique port-forward svc/frontend 8080:80
```

Từ host dùng SSH tunnel như lab cũ rồi mở `http://localhost:8080`. Đọc [RESULTS.md](RESULTS.md) để đối chiếu đúng trạng thái/phiên bản đã nghiệm thu, thay vì suy từ một Pod Running rằng mọi phép đo đều đạt.
