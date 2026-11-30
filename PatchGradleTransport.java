import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/** Adds one hook at the normal return of the pinned HTTP client configurer. */
final class PatchGradleTransport implements Opcodes {
    private static final String PREFIX = "org/gradle/internal/resource/transport/http/";
    private static final String DESCRIPTOR = "(Lorg/apache/http/impl/client/HttpClientBuilder;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("USAGE");
        ClassReader original = new ClassReader(Files.readAllBytes(Path.of(args[0])));
        if (!original.getClassName().equals(PREFIX + "HttpClientConfigurer")) {
            throw new IllegalArgumentException("PINNED_CLASS_NAME");
        }
        ClassWriter patched = new ClassWriter(original, ClassWriter.COMPUTE_MAXS);
        int[] counts = new int[2];
        original.accept(new ClassVisitor(ASM9, patched) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] exceptions) {
                MethodVisitor method = super.visitMethod(access, name, desc, sig, exceptions);
                if (!name.equals("configure") || !desc.equals(DESCRIPTOR)) return method;
                if ((access & ACC_STATIC) != 0) throw new IllegalArgumentException("CONFIGURE_SIGNATURE");
                counts[0]++;
                return new MethodVisitor(ASM9, method) {
                    @Override public void visitInsn(int opcode) {
                        if (opcode == RETURN) {
                            counts[1]++;
                            super.visitVarInsn(ALOAD, 1);
                            super.visitMethodInsn(INVOKESTATIC, PREFIX + "B368WireGuard", "configure", DESCRIPTOR, false);
                        }
                        super.visitInsn(opcode);
                    }
                };
            }
        }, 0);
        if (counts[0] != 1 || counts[1] != 1) throw new IllegalStateException("UNEXPECTED_HOOK_COUNT");
        Files.write(Path.of(args[1]), patched.toByteArray(), java.nio.file.StandardOpenOption.CREATE_NEW);
    }
}
