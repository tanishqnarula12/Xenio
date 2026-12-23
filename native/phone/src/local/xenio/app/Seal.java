package local.xenio.app;

import java.math.BigInteger;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.PrivateKey;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.security.spec.ECPoint;
import java.security.spec.ECPublicKeySpec;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.KeyAgreement;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Opens the sealed notes that XENIO sends (RFC 8291, the other half of app/ui/push.py). Only this phone holds the key. */
final class Seal {
    final String secret;
    final byte[] point, auth;

    private Seal(String secret, byte[] point, byte[] auth) { this.secret = secret; this.point = point; this.auth = auth; }

    static Seal fresh(byte[] auth) throws GeneralSecurityException {
        KeyPairGenerator maker = KeyPairGenerator.getInstance("EC");
        maker.initialize(new ECGenParameterSpec("secp256r1"));
        KeyPair pair = maker.generateKeyPair();
        ECPoint w = ((ECPublicKey) pair.getPublic()).getW();
        byte[] point = new byte[65];
        point[0] = 4;
        put(w.getAffineX(), point, 1);
        put(w.getAffineY(), point, 33);
        return new Seal(Base64.getEncoder().encodeToString(pair.getPrivate().getEncoded()), point, auth);
    }

    static Seal kept(String secret, String point, String auth) { return new Seal(secret, unb64(point), unb64(auth)); }

    static String b64(byte[] data) { return Base64.getUrlEncoder().withoutPadding().encodeToString(data); }

    static byte[] unb64(String text) { return Base64.getUrlDecoder().decode(text.replace("=", "")); }

    private static void put(BigInteger n, byte[] into, int at) {
        byte[] raw = n.toByteArray();
        int skip = Math.max(0, raw.length - 32), length = raw.length - skip;
        System.arraycopy(raw, skip, into, at + 32 - length, length);
    }

    byte[] open(byte[] sealed) throws GeneralSecurityException {
        if (sealed.length < 21 + 65 + 17 || sealed[20] != 65) throw new GeneralSecurityException("not a sealed note");
        byte[] salt = Arrays.copyOf(sealed, 16), theirs = Arrays.copyOfRange(sealed, 21, 86), body = Arrays.copyOfRange(sealed, 86, sealed.length);
        long record = ByteBuffer.wrap(sealed, 16, 4).getInt() & 0xffffffffL;
        if (body.length > record || theirs[0] != 4) throw new GeneralSecurityException("not one whole note");
        KeyFactory ec = KeyFactory.getInstance("EC");
        PrivateKey mine = ec.generatePrivate(new PKCS8EncodedKeySpec(Base64.getDecoder().decode(secret)));
        ECPoint w = new ECPoint(new BigInteger(1, Arrays.copyOfRange(theirs, 1, 33)), new BigInteger(1, Arrays.copyOfRange(theirs, 33, 65)));
        KeyAgreement dh = KeyAgreement.getInstance("ECDH");
        dh.init(mine);
        dh.doPhase(ec.generatePublic(new ECPublicKeySpec(w, ((java.security.interfaces.ECPrivateKey) mine).getParams())), true);
        byte[] input = derive(auth, dh.generateSecret(), join(bytes("WebPush: info\0"), point, theirs), 32);
        Cipher aes = Cipher.getInstance("AES/GCM/NoPadding");
        aes.init(Cipher.DECRYPT_MODE, new SecretKeySpec(derive(salt, input, bytes("Content-Encoding: aes128gcm\0"), 16), "AES"),
                new GCMParameterSpec(128, derive(salt, input, bytes("Content-Encoding: nonce\0"), 12)));
        byte[] plain = aes.doFinal(body);
        int end = plain.length - 1;
        while (end >= 0 && plain[end] == 0) end--;
        if (end < 0 || plain[end] != 2) throw new GeneralSecurityException("the note has no end");
        return Arrays.copyOf(plain, end);
    }

    private static byte[] derive(byte[] salt, byte[] input, byte[] info, int length) throws GeneralSecurityException {
        return Arrays.copyOf(hmac(hmac(salt, input), join(info, new byte[]{1})), length);
    }

    private static byte[] hmac(byte[] key, byte[] data) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac.doFinal(data);
    }

    private static byte[] bytes(String text) { return text.getBytes(StandardCharsets.ISO_8859_1); }

    private static byte[] join(byte[]... parts) {
        int n = 0;
        for (byte[] p : parts) n += p.length;
        ByteBuffer out = ByteBuffer.allocate(n);
        for (byte[] p : parts) out.put(p);
        return out.array();
    }
}
