import 'dart:ui';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:gajala/widgets/brand.dart';

void main() {
  test('render Android launcher assets', () async {
    for (final density in {
      'mdpi': 48,
      'hdpi': 72,
      'xhdpi': 96,
      'xxhdpi': 144,
      'xxxhdpi': 192,
    }.entries) {
      for (final adaptive in [true, false]) {
        final n = adaptive ? (density.value * 2.25).round() : density.value;
        final recorder = PictureRecorder();
        final canvas = Canvas(recorder);
        if (adaptive) {
          canvas.translate(n * .1375, n * .1375);
          canvas.scale(.725);
        }
        MarkPainter(
          foreground: adaptive,
        ).paint(canvas, Size.square(n.toDouble()));
        final img = await recorder.endRecording().toImage(n, n);
        final png = await img.toByteData(format: ImageByteFormat.png);
        File(
          'android/app/src/main/res/mipmap-${density.key}/${adaptive ? 'gajala_foreground' : 'ic_launcher'}.png',
        ).writeAsBytesSync(png!.buffer.asUint8List());
      }
    }
  });
}
