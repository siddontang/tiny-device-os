/* Wi-Fi: a second way to reach Jarvis (the first is the USB cable). Up to WIFI_NETS kept networks
   (NVS), the strongest one in range joined. A network comes from Jarvis over the link (the wire's
   "wifi": the admin page) or from the setup hotspot: the badge's own access point, WPA2 with a fresh
   password the shell shows on the screen, whose web page (any address: phones open it by themselves)
   lists the networks nearby and the kept ones. It runs only while the shell has it on, at most
   WIFI_SETUP_MS. All the work is one task's (an internal-RAM stack: NVS writes, the driver); the calls
   below only queue or read. SPDX-License-Identifier: Apache-2.0 */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "cloud_host.h"

#define WIFI_NETS 5
#define WIFI_JARVIS_DEFAULT JARVIS_CLOUD_HOST   /* the cloud Jarvis (wss://), until the page says another */
#define WIFI_SETUP_MS (10 * 60 * 1000)

bool wifi_ready(void);                              /* station has a usable IPv4 address */
void wifi_start(void);                               /* at boot: the task, joining a kept network */
bool wifi_set(const char *ssid, const char *pass);   /* keep it (first) and join it ("" pass: a kept one's own); "" ssid: forget them all */
bool wifi_retry_now(void);
bool wifi_edit(const char *ssid, const char *pass);
bool wifi_forget(const char *ssid);                  /* one kept network */
void wifi_setup(bool on);                            /* the setup hotspot */
void wifi_scan(void);                                /* listen for networks now ("nearby" in the state, for the shell) */
void wifi_jarvis(char *host, size_t n);              /* the cloud Jarvis's host name ("" none: this network's) */
/* {"status": "off" | "searching" | "joining" | "connected" | "not here", "ssid", "ip", "networks": [..],
   "jarvis": the cloud Jarvis, "setup": {"name", "password", "url"}; when secret (the shell's, not Jarvis's):
   the setup password, "scanning" and "nearby": [{"ssid", "rssi", "open"}], strongest first} */
size_t wifi_state_json(char *out, size_t n, bool secret);
/* Nearby networks and retry diagnostics, never the setup password. */
size_t wifi_debug_state_json(char *out, size_t n);
