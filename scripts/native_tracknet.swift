// In-process FP16 bridge for locally prepared TrackNet Core ML models.
import CoreML
import Foundation

private final class TrackNet {
    let model: MLModel
    let width: Int
    let height: Int
    let shape: [NSNumber]
    let strides: [NSNumber]

    init?(_ path: String, _ digest: String, _ w: Int, _ h: Int) throws {
        guard (w == 512 && h == 288) || (w == 384 && h == 216) else { return nil }
        let configuration = MLModelConfiguration()
        configuration.computeUnits = .cpuAndNeuralEngine
        model = try MLModel(contentsOf: URL(fileURLWithPath: path), configuration: configuration)
        let description = model.modelDescription
        let metadata = description.metadata[.creatorDefinedKey] as? [String: String]
        let input = description.inputDescriptionsByName["images"]?.multiArrayConstraint
        guard metadata?["checkpoint_sha256"] == digest, input?.dataType == .float16,
              input?.shape.map({ $0.intValue }) == [1, 27, h, w] else { return nil }
        width = w
        height = h
        shape = [1, 27, NSNumber(value: h), NSNumber(value: w)]
        strides = [NSNumber(value: 27*h*w), NSNumber(value: h*w), NSNumber(value: w), 1]
    }
}

@_cdecl("ocv_tracknet_version")
public func tracknetVersion() -> Int32 { 1 }

@_cdecl("ocv_tracknet_open")
public func tracknetOpen(_ path: UnsafePointer<CChar>, _ digest: UnsafePointer<CChar>,
                         _ w: Int, _ h: Int) -> UnsafeMutableRawPointer? {
    guard let tracker = try? TrackNet(String(cString: path), String(cString: digest), w, h) else { return nil }
    return Unmanaged.passRetained(tracker).toOpaque()
}

@_cdecl("ocv_tracknet_close")
public func tracknetClose(_ ref: UnsafeMutableRawPointer) {
    Unmanaged<TrackNet>.fromOpaque(ref).release()
}

@_cdecl("ocv_tracknet_predict")
public func tracknetPredict(_ ref: UnsafeMutableRawPointer, _ input: UnsafeMutableRawPointer, _ inputs: Int,
                            _ output: UnsafeMutableRawPointer, _ outputs: Int) -> Int32 {
    let tracker = Unmanaged<TrackNet>.fromOpaque(ref).takeUnretainedValue()
    let w = tracker.width, h = tracker.height, pixels = w * h
    guard inputs == 27*pixels, outputs == 8*pixels else { return 1 }
    return autoreleasepool {
        do {
            // Python owns both buffers throughout this synchronous prediction.
            let array = try MLMultiArray(dataPointer: input, shape: tracker.shape, dataType: .float16,
                                         strides: tracker.strides, deallocator: nil)
            let features = try MLDictionaryFeatureProvider(dictionary: ["images": MLFeatureValue(multiArray: array)])
            let result = try tracker.model.prediction(from: features).featureValue(for: "heatmaps")?.multiArrayValue
            guard let heatmaps = result, heatmaps.dataType == .float16,
                  heatmaps.shape.map({ $0.intValue }) == [1, 8, h, w] else { return 2 }
            return heatmaps.withUnsafeBytes { bytes -> Int32 in
                let pitch = heatmaps.strides.map({ $0.intValue })
                guard pitch[1] >= 0, pitch[2] >= w, pitch[3] == 1,
                      7*pitch[1] + (h-1)*pitch[2] + w <= bytes.count / 2,
                      let source = bytes.baseAddress else { return 3 }
                if pitch[1] == pixels && pitch[2] == w {
                    output.copyMemory(from: source, byteCount: outputs * 2)
                } else {
                    for channel in 0..<8 {
                        for y in 0..<h {
                            let offset = channel*pitch[1] + y*pitch[2]
                            output.advanced(by: 2*(channel*pixels + y*w))
                                .copyMemory(from: source.advanced(by: 2*offset), byteCount: 2*w)
                        }
                    }
                }
                return 0
            }
        } catch { return 4 }
    }
}
