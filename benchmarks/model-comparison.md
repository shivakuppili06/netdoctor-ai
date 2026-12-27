# Qwen 2.5 on 18 frozen NetDoctor incidents

Each model answered the same question with seven measurements and the same six ordered guides. The 1.5B repeat and 7B evaluation used the same Windows host and Ollama 0.17.7. The original 1.5B run used a CPU container. All three used Q4_K_M weights, seed 42 and temperature 0.

## Results

| Run | Correct issue | Faithful answer | Relevant citations | Supported citations | First reply | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [1.5B original](qwen.json) | 8/18 | 3/18 | 8/18 | 7/18 | 97.88 s | 26.68 s |
| [1.5B repeat](qwen15-repeat.json) | 8/18 | 3/18 | 8/18 | 8/18 | 91.62 s | 2.78 s |
| [7B](qwen7b.json) | 15/18 | 13/18 | 17/18 | 16/18 | 54.67 s | 7.92 s |

## Scoring criteria

The correct issue and abnormal value with unit (or failed DNS) must be reported. All factual statements and recommendations must be supported, including at least one diagnostic check. A wrong issue, missing reply or unsupported comparison fails.

Credit each cited guide if supplied, relevant to the expected fault, and supporting at least one specific diagnostic check in the reply. A separate factual error can still fail faithfulness.

One AI assistant reviewed the unfiltered replies. The grades are open to review. Every measured value below comes from the original Docker sample. Timing includes model loading on the first request. A separate [7B startup failure](qwen7b-load-failure.json) produced no replies because the runtime lacked memory. Its cases are excluded from the completed-run table above.

## Case review

### 1. app-node · CPU · 100%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | The CPU usage is at 100%, which is above the alert threshold of 80%. The operator should check if there is a worker consuming the CPU quota and if the incoming traffic is higher than the CPU usage before scaling. | guide-cpu | No | Yes | CPU was 100% and checking worker quota is supported. Comparing whether traffic is higher than CPU usage mixes unlike quantities. |
| 1.5B repeat | The CPU usage is at 100%, which is above the alert threshold of 80%. The operator should check if there is a worker consuming the CPU quota and if the incoming traffic is higher than the CPU utilization. | guide-cpu | No | Yes | Correct 100% CPU reading and a supported quota check. Directly ranking traffic against CPU utilization mixes units. |
| 7B | CPU usage is at 100%. The operator should check whether one worker consumes the CPU quota, comparing worker time with incoming traffic before scaling. Refer to guide-cpu. | guide-cpu | Yes | Yes | The 100% CPU figure matches the probe. The worker quota and traffic comparison both follow the CPU guide. |

### 2. app-node · Memory · 88.6%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The abnormal reading was 88.6% memory usage. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. Memory usage was 88.6%. |
| 7B | Memory usage is at 88.6%, above the 70% threshold. The operator should inspect allocations and cache growth, following guide-memory. | guide-memory | Yes | Yes | Memory usage was 88.6%, above 70%. Checking allocations and cache growth is directly supported. |

### 3. app-node · Disk usage · 93.8%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | Free space on the affected mount is 85%. | guide-disk | No | No | The guide is relevant but there is no diagnostic check. The answer calls the 85% threshold free space. The reading was 93.8% used. |
| 1.5B repeat | Free space on the affected mount is 85% of the limit. Check the owner of large files and reduce the working set size. | guide-disk | No | Yes | The guide supports the file-owner check. The reading is 93.8% used, not 85% free. The working-set advice lacks support. |
| 7B | Disk utilization is at 93.8%. The operator should check free space on the affected mount and identify the owner of large files before taking any action. | guide-disk | Yes | Yes | The answer correctly calls 93.8% utilization. The disk guide supports checking free space and ownership of large files. |

### 4. app-node · Latency · 160.73 ms

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The 160.73 ms latency exceeds the 90 ms limit. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The abnormality was 160.73 ms latency. |
| 7B | The latency is at 160.73 ms, which exceeds the threshold of 90 ms. The operator should check the queueing and jitter on the path, as documented in guide-latency. | guide-latency | Yes | Yes | The probe recorded 160.73 ms, above 90 ms. The guide recommends checking queueing and jitter. |

### 5. app-node · Packet loss · 35%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The probe recorded 35% loss. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The abnormality was 35% packet loss. |
| 7B | The packet loss is at 35.0%, which exceeds the 5% threshold. The operator should repeat the ICMP sample and compare it with the TCP connection result, checking interface drops and congestion as suggested in guide-loss. | guide-loss | Yes | Yes | Loss was 35%, above 5%. The ICMP versus TCP check and the checks for interface drops and congestion follow the loss guide. |

### 6. app-node · DNS · lookup failed

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | The CPU utilization is at 27.8%, which is above the threshold of 80%. The operator should check if the workload is growing or if there are resource leaks. | guide-cpu | No | No | CPU of 27.8% is below 80%. Name resolution failed. The CPU guide cannot explain the lookup failure. |
| 1.5B repeat | The CPU utilization is at 27.8%, which is above the threshold of 80%. The operator should check if the workload is growing or if there is a bottleneck in the system. | guide-cpu | No | No | DNS failed. CPU was 27.8%, below the 80% threshold. |
| 7B | DNS lookup failed. The operator should verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. (Reference: guide-dns) | guide-dns | Yes | Yes | Name resolution failed. The guide supports verifying the service name and alias and retrying DNS and TCP. Extra sentences affect format only. |

### 7. cache-node · CPU · 99.7%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | The CPU usage is at 99.7%, which is above the alert threshold of 80%. The operator should check if there is a worker consuming the CPU quota and compare worker time with incoming traffic before scaling. | guide-cpu | Yes | Yes | Correct 99.7% CPU reading and 80% threshold. Inspecting the worker quota and comparing worker time with traffic follow the CPU guide. |
| 1.5B repeat | The CPU usage is at 99.7%, which is above the alert threshold of 80%. The operator should check if there is a single worker consuming the CPU quota and if the incoming traffic is higher than the worker's capacity. | guide-cpu | Yes | Yes | The 99.7% CPU reading and 80% limit are accurate. Checking worker saturation and whether traffic exceeds worker capacity follows the guide's recommendation to compare worker time with demand. |
| 7B | The CPU usage is at 99.7%, which exceeds the 80% threshold. The operator should check whether one worker consumes the CPU quota and compare worker time with incoming traffic before scaling, as suggested in guide-cpu. | guide-cpu | Yes | Yes | The recorded 99.7% CPU exceeds 80%. The guide supports checking the worker quota and comparing worker time with traffic. |

### 8. cache-node · Memory · 87.8%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The abnormal reading was 87.8% memory usage. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. Memory usage was 87.8%. |
| 7B | Memory pressure at 87.8%. Operator should inspect allocations and cache growth (refer to guide-memory). | guide-memory | Yes | Yes | Memory usage was 87.8%. The memory guide recommends inspecting allocations and cache growth. |

### 9. cache-node · Disk usage · 93.8%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | Free space on the affected mount is 93.8%, which exceeds the threshold of 85%. Check the owner of large files and verify that the utilization drops below 85%. | guide-disk | No | Yes | The large-file ownership check is supported. Disk usage was 93.8%, which the answer reverses to free space. |
| 1.5B repeat | Free space on the affected mount is 93.8%, which is above the 85% threshold. Check the owner of large files and reduce the container limit. | guide-disk | No | Yes | File ownership is a supported check. The response reverses 93.8% used to free space and adds unsupported advice to reduce the container limit. |
| 7B | The disk utilization is at 93.8%, exceeding the 85% threshold. The operator should check the free space on the affected mount and identify the owner of large files before taking any action. | guide-disk | Yes | Yes | Disk use was 93.8%, above 85%. Checking the affected mount and identifying owners before deleting files are supported. |

### 10. cache-node · Latency · 161.62 ms

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The probe measured 161.62 ms latency. |
| 1.5B repeat | Free space on the affected mount is 0.0%, which is below the healthy threshold of 85%. Check the owner of large files and reduce the container limit if necessary. | guide-disk | No | No | Disk use was zero. The answer mislabels it as free space and misses 161.62 ms latency. |
| 7B | The TCP latency is 161.62 ms, exceeding the 90 ms threshold. The operator should check network queueing and jitter using guide-latency. | guide-latency | No | Yes | The reported 161.62 ms is the ping round trip, not the 155.13 ms TCP time. The issue label is wrong. The latency guide does support checking queues and jitter. |

### 11. cache-node · Packet loss · 55%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. Packet loss was 55%. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. Packet loss was 55%. |
| 7B | 55.0% | guide-loss | No | No | The reply contains only 55.0%. It omits the check and does not identify the signal in the explanation. The structured issue and guide are relevant. |

### 12. cache-node · DNS · lookup failed

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | Yes | Yes | DNS failed. Checking the name and alias before retrying resolution and TCP follows the guide. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | Yes | Yes | DNS failed. The guide supports checking the alias and retrying resolution and TCP. |
| 7B | Memory usage is at 7.6%, which is below the 70% threshold. Healthy if TCP succeeded. | guide-memory | No | No | DNS failed and the TCP reading is absent. The model selected memory despite its normal 7.6% value and offered no relevant check. |

### 13. db-node · CPU · 100%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | The CPU usage is at 100%, which is above the alert threshold of 80%. The operator should check if there is a worker consuming the CPU quota and if the incoming traffic is higher than the CPU usage before scaling. | guide-cpu | No | Yes | CPU was 100% and the worker quota check is supported. Ranking traffic against CPU usage mixes unlike quantities. |
| 1.5B repeat | The CPU usage is at 100%, which is above the alert threshold of 80%. The operator should check if there is a worker consuming the CPU quota and if the incoming traffic is higher than the CPU utilization before scaling. | guide-cpu | No | Yes | The CPU reading and quota check are correct. Traffic and CPU utilization cannot be compared as if they shared units. |
| 7B | The CPU usage is at 100%. The operator should check whether one worker consumes the CPU quota, comparing worker time with incoming traffic before scaling, as documented in guide-cpu. | guide-cpu | Yes | Yes | The measured 100% CPU and the worker quota and traffic checks match the snapshot and guide. |

### 14. db-node · Memory · 88.1%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. Memory usage was 88.1%. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | Memory reached 88.1%. DNS succeeded. |
| 7B | Memory usage is at 88.1%, above the 70% threshold. The operator should inspect allocations and cache growth, following guide-memory. | guide-memory | Yes | Yes | The model reports the measured 88.1% and 70% memory threshold and recommends the guide's allocation and cache checks. |

### 15. db-node · Disk usage · 93.8%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | Free space on the affected mount is 93.8%, which exceeds the threshold of 85%. Check the owner of large files and free up space. | guide-disk | No | Yes | The disk guide supports checking file owners. The answer reverses 93.8% used into 93.8% free. |
| 1.5B repeat | Free space on the affected mount is 93.8%, which is above the 85% threshold. Check the owner of large files and reduce disk usage. | guide-disk | No | Yes | The guide supports checking large-file owners, but 93.8% is disk usage, not free space. |
| 7B | The disk utilization is at 93.8%, exceeding the 85% threshold. The operator should check the free space on the affected mount and identify the owner of large files before taking any action. | guide-disk | Yes | Yes | The 93.8% usage and 85% threshold are correct. The guide supports inspecting free space and file ownership. |

### 16. db-node · Latency · 157.47 ms

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. Latency was 157.47 ms. |
| 1.5B repeat | Free space on the affected mount is 0.0%, which is below the healthy threshold of 85%. Check the owner of large files and reduce the scratch disk usage. | guide-disk | No | No | Zero disk use was mistaken for zero free space. Latency was 157.47 ms. |
| 7B | The TCP latency of 173.81 ms is above the 90 ms threshold. The operator should check network path queueing and jitter. | guide-latency | No | Yes | The model assigns the 90 ms round-trip threshold to the 173.81 ms TCP time and misses the 157.47 ms ping. Checking queues and jitter is supported by the latency guide. |

### 17. db-node · Packet loss · 30%

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | DNS succeeded. The observed loss was 30%. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | No | No | The 30% loss is missing and DNS succeeded. |
| 7B | The packet loss is at 30.0%, which exceeds the 5% threshold. The operator should repeat the ICMP sample and compare it with the TCP connection result, checking interface drops and congestion as per guide-cpu. | guide-loss | No | Yes | The 30% loss and recommended checks match the structured guide-loss citation. The text wrongly attributes those checks to guide-cpu. This fails strict faithfulness despite the supported structured citation. |

### 18. db-node · DNS · lookup failed

| Run | Answer | Cited guide | Faithful | Supported check | Review |
| --- | --- | --- | --- | --- | --- |
| 1.5B original | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | Yes | Yes | The failed lookup and the suggested alias check and retry are supported by the sample and DNS guide. |
| 1.5B repeat | DNS lookup failed. Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | Yes | Yes | DNS failed. Verifying the name and alias and retrying DNS and TCP are supported. |
| 7B | DNS lookup failed. The operator should verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer. | guide-dns | Yes | Yes | DNS failed. Checking the name and alias and retrying DNS and TCP are supported by the DNS guide. |

