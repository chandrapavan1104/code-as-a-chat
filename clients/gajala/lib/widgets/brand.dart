import 'dart:math' as math;
import 'package:flutter/material.dart';

/// Draw the same open G and message tail on the launcher and in the app.
class GajalaMark extends StatelessWidget {
  final double size;
  const GajalaMark({super.key, this.size = 36});
  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: CustomPaint(size: Size.square(size), painter: const MarkPainter()),
  );
}

class MarkPainter extends CustomPainter {
  final bool foreground;
  const MarkPainter({this.foreground = false});
  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.scale(size.width / 100);
    if (!foreground) {
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          const Rect.fromLTWH(0, 0, 100, 100),
          const Radius.circular(29),
        ),
        Paint()
          ..shader = const LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [Color(0xff6756e6), Color(0xff33278b)],
          ).createShader(const Rect.fromLTWH(0, 0, 100, 100)),
      );
    }
    final pen = Paint()
      ..isAntiAlias = true
      ..color = Colors.white
      ..style = PaintingStyle.stroke
      ..strokeWidth = 11
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    final g = Path()
      ..addArc(
        const Rect.fromLTWH(21, 19, 58, 58),
        -math.pi * .31,
        -math.pi * 1.64,
      )
      ..lineTo(51, 52.5);
    canvas.drawPath(g, pen);
    canvas.drawPath(
      Path()
        ..moveTo(28, 61)
        ..lineTo(24, 86)
        ..quadraticBezierTo(24, 88, 27, 86)
        ..lineTo(49, 74)
        ..close(),
      Paint()..color = Colors.white,
    );
    canvas.drawCircle(
      const Offset(80, 26),
      7,
      Paint()..color = const Color(0xff77f5d4),
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(MarkPainter old) => old.foreground != foreground;
}
