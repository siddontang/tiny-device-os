/* Public-key enrollment for the certificate-verified production endpoint only.
 * No long-term secret leaves NVS. The LAN and USB use the original protocol. */
#pragma once
#ifdef ESP_PLATFORM
#include "mbedtls/ecp.h"
#include "mbedtls/platform_util.h"
#include "esp_random.h"
#include "cloud_host.h"

static int cloud_rng(void *ctx, unsigned char *out, size_t n)
{
    (void)ctx;
    esp_fill_random(out, n);
    return 0;
}

/* With no peer, return the local SEC1 point. Otherwise return the ECDH
 * point for a validated server ephemeral key. */
static bool cloud_point(const char *key, const char *peer, unsigned char point[65])
{
    mbedtls_ecp_group g;
    mbedtls_ecp_point p, q;
    mbedtls_mpi d;
    mbedtls_ecp_group_init(&g);
    mbedtls_ecp_point_init(&p);
    mbedtls_ecp_point_init(&q);
    mbedtls_mpi_init(&d);
    char scalar[65];
    size_t n = 0;
    jv_hmac_hex(key, "jarvis-cloud-id-v1", scalar);
    bool ok = !mbedtls_ecp_group_load(&g, MBEDTLS_ECP_DP_SECP256R1) &&
              !mbedtls_mpi_read_string(&d, 16, scalar) && !mbedtls_ecp_check_privkey(&g, &d);
    mbedtls_platform_zeroize(scalar, sizeof scalar);
    if (ok && peer) {
        unsigned char encoded[65];
        ok = strlen(peer) == 130 && strspn(peer, "0123456789abcdef") == 130;
        if (ok) {
            for (int i=0; i<65; ++i) {
                char byte[] = {peer[2*i], peer[2*i+1], 0};
                encoded[i] = (unsigned char)strtoul(byte, NULL, 16);
            }
            ok = encoded[0] == 4 && !mbedtls_ecp_point_read_binary(&g,&p,encoded,65) &&
                 !mbedtls_ecp_check_pubkey(&g,&p);
        }
    }
    ok = ok && !mbedtls_ecp_mul(&g,&q,&d,peer ? &p : &g.G,cloud_rng,NULL) &&
         !mbedtls_ecp_point_write_binary(&g,&q,MBEDTLS_ECP_PF_UNCOMPRESSED,&n,point,65) && n==65;
    mbedtls_mpi_free(&d);
    mbedtls_ecp_point_free(&q);
    mbedtls_ecp_point_free(&p);
    mbedtls_ecp_group_free(&g);
    return ok;
}

static bool cloud_hello(jv_client_t *c, cJSON *hello)
{
    if (!c->ws.tls || strcmp(c->host, JARVIS_CLOUD_HOST)) return false;
    unsigned char point[65];
    if (!cloud_point(c->key, NULL, point)) return false;
    char pub[131], id[144], pin[65];
    jv_hex(point,65,pub);
    snprintf(id,sizeof id,"%s:%s",c->device,pub);
    jv_sha256_text(id,strlen(id),pin);
    jv_log("cloud public fingerprint %s", pin);
    return cJSON_AddStringToObject(hello,"p256",pub) != NULL;
}

static bool cloud_session(jv_client_t *c, const char *peer, const char *cn, const char *sn)
{
    unsigned char point[65], data[160];
    if (!cloud_point(c->key,peer,point)) return false;
    /* X9.63 KDF, one SHA-256 block, shared info bound to the handshake. */
    memcpy(data,point+1,32);
    memcpy(data+32,"\0\0\0\1",4);
    int n=snprintf((char *)data+36,sizeof data-36,"jarvis-cloud-v1:%s:%s:%s",c->device,cn,sn);
    bool ok = n>0 && n<(int)sizeof(data)-36;
    if (ok) jv_sha256_text(data,36+n,c->session_key);
    mbedtls_platform_zeroize(data,sizeof data);
    mbedtls_platform_zeroize(point,sizeof point);
    return ok;
}
#endif
