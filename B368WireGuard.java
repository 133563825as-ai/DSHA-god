package org.gradle.internal.resource.transport.http;

import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import org.apache.http.Header;
import org.apache.http.HttpClientConnection;
import org.apache.http.HttpException;
import org.apache.http.HttpHost;
import org.apache.http.HttpRequest;
import org.apache.http.HttpResponse;
import org.apache.http.impl.client.HttpClientBuilder;
import org.apache.http.protocol.HttpContext;
import org.apache.http.protocol.HttpCoreContext;
import org.apache.http.protocol.HttpRequestExecutor;

/** Disposable Gradle 9.3.1 transport guard; leaves TLS and repository declarations intact. */
public final class B368WireGuard extends HttpRequestExecutor {
    public static void configure(HttpClientBuilder builder) {
        builder.disableAutomaticRetries().setRequestExecutor(new B368WireGuard());
    }

    public static String retryAfter(Header[] headers) {
        if (headers.length == 0) return "missing";
        if (headers.length != 1) return "invalid";
        String value = headers[0].getValue();
        if (value == null || value.length() > 64) return "invalid";
        value = value.trim();
        if (value.matches("[0-9]{1,12}")) {
            long delay = Long.parseLong(value);
            return delay <= 604800 ? Long.toString(delay) : "over_7d";
        }
        try {
            long delay = Math.max(0, ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME)
                .toEpochSecond() - Instant.now().getEpochSecond());
            return delay <= 604800 ? Long.toString(delay) : "over_7d";
        } catch (RuntimeException ignored) {
            return "invalid";
        }
    }

    static String originalOrigin(HttpContext context, String target) {
        Object value = context.getAttribute(HttpCoreContext.HTTP_TARGET_HOST);
        if (!(value instanceof HttpHost host) || !target.matches("/[A-Za-z0-9_.+~%/\\-]{1,1000}") ||
            target.contains("/../") || target.endsWith("/..") || target.contains("%")) return null;
        if (Boolean.getBoolean("b368.wire.guard.loopback")) {
            return host.getSchemeName().equals("http") && host.getHostName().equals("127.0.0.1") &&
                host.getPort() > 0 ? "LOOPBACK" : null;
        }
        if (!host.getSchemeName().equals("https") || (host.getPort() != -1 && host.getPort() != 443)) return null;
        return switch (host.getHostName()) {
            case "maven-central.storage-download.googleapis.com" -> target.startsWith("/maven2/") ? "CENTRAL_MIRROR" : null;
            case "storage-download.googleapis.com" -> target.startsWith("/maven-central/maven2/") &&
                target.equals(context.removeAttribute("b368.mirror.allowed.path")) ? "CENTRAL_MIRROR" : null;
            case "dl.google.com" -> target.startsWith("/dl/android/maven2/") ? "GOOGLE" : null;
            case "plugins.gradle.org" -> target.startsWith("/m2/") ? "PLUGIN_PORTAL" : null;
            case "jitpack.io" -> "JITPACK";
            case "maven.mozilla.org" -> target.startsWith("/maven2/") ? "MOZILLA" : null;
            default -> null;
        };
    }

    static boolean allowedMirrorRedirect(HttpContext context, String target, int status, Header[] locations) {
        if (status != 301 && status != 302 && status != 303 && status != 307 && status != 308) return false;
        Object value = context.getAttribute(HttpCoreContext.HTTP_TARGET_HOST);
        if (!(value instanceof HttpHost host) || !host.getHostName().equals("maven-central.storage-download.googleapis.com") ||
            context.getAttribute("b368.mirror.redirect.used") != null || locations.length != 1) return false;
        String location = locations[0].getValue();
        String expectedPath = "/maven-central" + target;
        if (!URI.create("https://storage-download.googleapis.com" + expectedPath).toASCIIString().equals(location)) return false;
        context.setAttribute("b368.mirror.redirect.used", Boolean.TRUE);
        context.setAttribute("b368.mirror.allowed.path", expectedPath);
        return true;
    }

    private static void halt(int code, String marker) {
        String receipt = System.getProperty("b368.wire.guard.stop");
        if (receipt != null) {
            try {
                Files.writeString(Path.of(receipt), marker + "\n", StandardOpenOption.CREATE_NEW, StandardOpenOption.SYNC);
            } catch (IOException error) {
                marker = "B368_NET_STOP=RECEIPT_IO";
                code = 74;
            }
        }
        System.err.println(marker);
        System.err.flush();
        Runtime.getRuntime().halt(code);
    }

    @Override
    public HttpResponse execute(HttpRequest request, HttpClientConnection connection, HttpContext context)
        throws IOException, HttpException {
        synchronized (B368WireGuard.class) {
            String method = request.getRequestLine().getMethod();
            if (!method.equals("GET") && !method.equals("HEAD")) halt(74, "B368_NET_STOP=METHOD");
            String origin = originalOrigin(context, request.getRequestLine().getUri());
            if (origin == null) halt(74, "B368_NET_STOP=ORIGIN");
            HttpResponse response;
            try {
                response = super.execute(request, connection, context);
            } catch (IOException | HttpException error) {
                halt(74, "B368_NET_STOP=TRANSPORT");
                throw error;
            }
            int status = response.getStatusLine().getStatusCode();
            boolean redirect = status >= 300 && status < 400 && status != 304;
            if (redirect && allowedMirrorRedirect(context, request.getRequestLine().getUri(), status, response.getHeaders("Location"))) {
                return response;
            }
            if (status == 429 || redirect) {
                String receipt = System.getProperty("b368.wire.guard.stop");
                if (receipt != null) {
                    try {
                        Files.writeString(Path.of(receipt + ".private-target"), origin + "\n" + request.getRequestLine().getUri() + "\n",
                            StandardOpenOption.CREATE_NEW, StandardOpenOption.SYNC);
                    } catch (IOException error) {
                        // The bounded status is still authoritative; absence of optional detail is not a new request.
                    }
                }
                if (redirect) halt(74, "B368_NET_STOP=REDIRECT:" + status + ":" + origin);
                halt(73, "B368_NET_STOP=429:" + retryAfter(response.getHeaders("Retry-After")) + ":" + origin);
            } else if (status == 401 || status == 403 || status == 407 || status >= 500) {
                halt(74, "B368_NET_STOP=HTTP:" + status);
            }
            return response;
        }
    }
}
