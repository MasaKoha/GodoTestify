using Godot;

/// <summary>見本のボタンが受けた入力を C# からメールボックスに公開する。</summary>
public partial class Counter : Button
{
    private int _count;

    public override void _Ready()
    {
        GetNode("/root/GodoTestify").Call("register_state", "sample.count", Callable.From(() => _count));
    }

    public override void _Pressed()
    {
        _count++;
        Text = $"Count: {_count}";
    }
}
