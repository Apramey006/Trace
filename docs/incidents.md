# Common incidents involving AGVs, Pickers and Palletizers 

**1\.  Fleet deadlock or gridlock (AGVs)**                            

- Robots can block each other so that none can move, which stalls throughput. Avoiding deadlock gets harder when tasks keep arriving continuously in a fulfillment warehouse running dozens to hundreds of AGVs.   
- [Real deployments add complications](https://www.researchgate.net/publication/371019271_Hierarchical_Traffic_Management_of_Multi-AGV_Systems_With_Deadlock_Prevention_Applied_to_Industrial_Environments) such as load/unload locations, weak connections, a predefined roadmap constrained by the plant layout, vehicle errors, and dynamic obstacles.  
- A deadlock is really a cycle across several machines, which is a strong argument for correlating logs across machines.

**Platform role:** Mitigation and prevention, not live fixing. The fleet manager (FMS) owns traffic control and has to resolve a deadlock in milliseconds to seconds, so our platform shouldn’t sit in that loop. Our edge is the cross-machine, cross-time view the FMS lacks. Use it three ways:

1. Forensics: reconstruct each deadlock and find out why it formed.  
2. Early warning: flag near-deadlocks minutes ahead. Optionally push a hint through the FMS API, such as holding task release or rerouting.  
3. Prescriptions: recommend layout, dispatch, and policy changes so deadlocks stop recurring.

**2\. Repeated failed picks (Picker)**                 

- When a computed grasp fails to lift and remove the object, the bin is often left unchanged. Because the sensor input is the same, the system retries the same grasp over and over.   
- **Clutter makes this worse:** [**in one 2026 simulation**](https://arxiv.com/abs/2007.10420), grasp success fell from 86.7% on an isolated object to 53.3% in an eight-object pile.   
- Perception also fails on certain items. A CMU team found that specular items such as water bottles and glue sticks produced sparse point clouds, which made it hard to compute correct grasp surfaces.

**Platform role**: prevention and post-incident analysis, and making recommendations on fixing robotic arm/orientation and what products are best processed using robots vs manually.

**3\. Robots collide with each other and start a battery fire (AGVs and grid robots)**  
In 2021, three mobile robots in Ocado’s automated storage and retrieval system grid collided at its Erith site and started a fire. It took 100 firefighters more than 12 hours to tackle. Two years earlier, at Ocado’s Andover site, a fault in a battery charging unit set fire to the plastic lid of a picking robot, and the site had been providing about 10 percent of Ocado’s UK capacity. That fire destroyed the building.

**Incident source**: [here](https://www.robotics247.com/photo/five_robotics_failures_what_developers_can_learn_from_them/0)

**Platform role**: prevention and post-incident analysis

**4\. A robot moves unexpectedly and strikes a worker (AGV and cell robots)**

- [A 2024 study of OSHA Severe](https://arxiv.org/pdf/2005.07474) Injury Reports identified 77 robot-related accidents from 2015-2022. Of these, 54 involved stationary robots, resulting in 66 injuries, mainly finger amputations and fractures to the head and torso.   
- A Finnish study of severe accidents found that most occurred when the robot moved unexpectedly (from the worker’s point of view) within the robot working area, and inadequate safeguarding was a significant cause.  
- **Note:** This is anecdotal but I did follow up research and found cases of people getting fractured owing to collision with AGVs and fatal accidents with palletizers

**Note:**

- This is a challenging problem because it involves looking at human factors as well, including their workload at a given moment or their position relative to the machine when it struck (versus what the position should have been). It may involve us using things like footage of the warehouse floor.  
- Hopefully, insights from our platforms can also help warehouses build better safeguard mechanisms after observing repeated injuries of the same kind.  
- Worth looking into imo

**Platform role**: prevention and post-incident analysis, never the safety function

# 

# 

# Archive

**2\. Some documented failed pickups**

* **Amazon Picking Challenge (2015–2017):** team papers explicitly analyzed failure modes like clutter, transparent items, and deformable packaging.  
* **ARMBench (2023):** Amazon released this large dataset from a production pick-and-place workcell. It labels failures such as multi-picks and package defects.  
* **Vendors** like RightHand Robotics, Covariant, and Berkshire Grey publish pick rates and treat retries and exceptions as core metrics.

**4\. Typical “unexpected movement” scenarios to look for**

* A robot resumes after a pause while a worker is clearing a jam. This is a common pattern in palletizer fatalities.  
* An interlock is bypassed or muted, or the cell is in manual or teach mode with someone inside.  
* An AGV’s scanner field is too short for its speed, or a person steps out from a blind corner or rack end.

- 

# 

**Ranked Incidents**

| Problem | How often | Cost per event | Expected cost overall | Diagnosable from logs? |
| ----- | ----- | ----- | ----- | ----- |
| **Fleet deadlock** | Frequent (daily–weekly) | Low–medium: minutes of stalled throughput, plus a person to clear it | **Medium** (small losses add up) | **Highest.** The whole event lives in fleet-manager data: paths, reservations, wait times. |
| **Repeated failed picks** | Very frequent (daily) | Low: seconds of lost time each | **Medium-high** (small losses that add up) | **High.** Robot logs have the grasp attempts, retries, vacuum readings, and SKU. |
| **Robot strikes a worker** | Rare | High | **High** (rare, but severe and legally exposed) | **Medium.** Machine state is logged, but you need people’s locations too (scanners, badges, cameras). |
| **Robot collision / battery fire** | Very rare | Extreme | **Low–medium** (big when it happens) | **Collision: high. Fire: medium-low.** Battery health data helps, but fires often destroy the evidence. |

**Overall ranking**

1. **Fleet deadlock:** the easiest win. It’s fully diagnosable from data we ingest, and frequent enough to show value in the first weeks.

2. **Repeated failed picks**: high volume and easy to diagnose. The **catch** is that pick-system vendors already optimize this in-house, so we’d be competing with them.

3. **Robot strikes a worker**: the **highest-stakes problem** and the strongest story for a buyer, but you need **people-location data** on top of machine logs.

4. **Robot collision / battery fire**: worth monitoring battery health and near-collisions, but it’s too rare to build the product around.

**1\. Fleet deadlock or gridlock (AGVs)**

**Data to leverage:**

* **FMS / traffic:** path plans, node and segment reservations, lock waits, replans, and the deadlock-recovery actions taken.  
* **AGV telemetry:** pose, velocity, state (moving, waiting, blocked), error codes, battery.  
* **WMS / WES:** task arrival rate, origin and destination pairs, and queue depth at load/unload stations.  
* **Network:** RSSI, roaming events, latency, packet loss. Stale reservations from weak links are a classic trigger.  
* **Environment:** safety-scanner stops from people and forklifts, blocked aisles, the layout or roadmap graph.  
* **Clock sync:** cross-machine correlation fails without it, so make it a first-class requirement.

**Kinds of prescriptions/recommendations we can make:**

* One-way lanes, passing bays, or buffer spots at hotspot nodes.  
* Caps on work-in-progress per zone, plus throttled task release when density spikes.  
* Dispatch rules that avoid assigning opposing flows through the same corridors.  
* Staggered charging schedules.  
* Wi-Fi fixes in dead zones that correlate with stalls.  
* Fleet-size guidance, since past a certain point adding AGVs lowers throughput.

**2\.  Picker misses**

| Log | Source | Why it matters |
| ----- | ----- | ----- |
| **Grasp attempt record** (pose, confidence, retry count, pose hash) | Picking software or cell controller (the vendor’s perception and grasp stack, via its API or ROS logs) | Detects the retry loop: same pose, same scene, repeated. |
| **Vacuum / gripper sensor trace** (pressure, seal time, finger force) | End-effector controller; vacuum sensors read through the PLC or robot I/O | Separates no-seal, slip, and mid-transfer drop, and shows cup wear or clog drift over time. |
| **Perception quality per attempt** (valid-depth %, object count in bin) | Vision system: 3D camera plus segmentation software | Explains failures from shiny or clear items and clutter. |
| **Pick outcome confirmation** (weight change, barcode scan at place) | Cell load cell or scale and place-station scanner, often reported to the WES | Ground truth on success, which also catches multi-picks. |
| **SKU attributes** (packaging type, weight, dimensions) | WMS item master | Groups failures by item type to find problem SKUs. |

**What this enables:**

* Detect retry loops in real time and break them: perturb the bin, re-image from another angle, blacklist that grasp, or route to a human after N tries.  
* Rank SKUs by failure rate so the worst ones go to manual picking or a packaging change.  
* Catch hardware drift, like a rising vacuum baseline, before pick rates fall.

**3\.  Robotic Collisions**

| Log | Source | Why it matters |
| ----- | ----- | ----- |
| **Bot position, speed, and path reservations** | Grid or fleet controller | Reconstructs the collision and catches near-misses, like two bots allocated overlapping cells. |
| **Communication health: packet loss, latency, dropped commands** | Wireless network / access points, controller comms logs | Bots acting on stale commands are a likely collision trigger. |
| **Impact and bot health after collision: accelerometer spikes, fault codes** | Onboard bot controller | Flags a bot that took a hit, which may have damaged its battery, so it can be quarantined before it goes back into service. |
| **Battery management system data: cell voltages, temperatures, current, state of charge, internal resistance, faults** | Onboard BMS | Thermal runaway precursors include cell temperature rise, voltage imbalance, and resistance creep. |
| **Charger telemetry: charge current and voltage, charger temperature, fault codes** | Charging station controller | The Andover fire started at a charger. Abnormal charge profiles are an early warning. |
| **Fire precursor sensing: off-gas (VOC, H₂, CO), aspirating smoke detection, thermal cameras over the grid** | Building fire/life-safety system, environmental sensors | Off-gas usually comes before visible smoke, giving minutes rather than seconds to isolate bots and respond. |

**4\.  A robot moves unexpectedly and strikes a worker (AGV and cell robots)**

| Log | Source | Why |
| ----- | ----- | ----- |
| **Safety events:** field intrusions, protective stops, e-stops, door interlock opens, mode changes, bypass or muting | Safety PLC, robot safety controller, AGV safety scanner | Core near-miss signal; frequent bypasses are a red flag. |
| **Machine motion state:** speed, program step, restart-after-stop events | Robot controller / FMS | Shows when and how the machine moved relative to a person. |
| **Human position:** where people were vs. where they should have been | RTLS tags (UWB) or video analytics on floor cameras | The “unexpected” part. |
| **Workload context:** task rate, hours into shift, overtime, interruptions | WMS / labor management system | Captures human factors like fatigue and rushing. |
| **Maintenance and jam records:** tickets, lockout/tagout entries | CMMS / maintenance logs | Shows whether people entered cells without proper lockout. |