/* The cloud Jarvis this firmware belongs to: the default address (until the Wi-Fi page sets another) and
   the only host the badge offers its P-256 public key to (jarvis/jv_cloud.h), over certificate-verified TLS.
   A fork that runs its own deployment changes it here, or builds with -DJARVIS_CLOUD_HOST=\"host\".
   SPDX-License-Identifier: Apache-2.0 */
#pragma once

#ifndef JARVIS_CLOUD_HOST
#define JARVIS_CLOUD_HOST "siddon-jarvis.vercel.app"
#endif
